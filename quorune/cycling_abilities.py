from __future__ import annotations

"""Typed Cycling and Typecycling activation descriptors.

The represented grammar covers ordinary fixed mana, one colored hybrid
symbol, a fixed two-life payment and reviewed variable self-discard prices.
Other hybrid, variable, Phyrexian, snow, and nonmana prices remain outside
these descriptors.
"""

from dataclasses import dataclass
import re
from typing import Any, Mapping

from _quorune_rules_native import ActivationPriceCompiler

from .activation_mana_cost import fixed_complex_activation_mana_options
from .fixed_mana_abilities import MANA_COST_KEYS
from .replacement.immutable import FrozenMap, thaw_value
from .util import mana_cost_to_vector


CYCLING_HANDLER_ID = "ability.activated.cycling.v1"
VARIABLE_CYCLING_HANDLER_ID = "ability.activated.cycling.v2"
VARIABLE_CYCLING_CAPABILITY = "activation.cycling.announced_x"
VARIABLE_CYCLING_PRICE = "{X}{1}{U}"
VARIABLE_CYCLING_PRICES = frozenset({VARIABLE_CYCLING_PRICE, "{X}{2}{W}", "{X}{2}{R}", "{X}{G}{G}"})
SACRIFICE_LAND_CYCLING_COST = "Sacrifice a land"
SACRIFICE_LAND_CYCLING_CAPABILITY = "activation.selected_zone_change.fixed"
TYPECYCLING_HANDLER_ID = "ability.activated.typecycling.v1"
CYCLING_MECHANIC_ID = "cycling"


def _sacrifice_land_choice() -> Any:
    from .activation_cost_choice import CostChoice
    from .object_predicate import ObjectQuerySpec

    return CostChoice(
        kind="sacrifice_one",
        count=1,
        zone="battlefield",
        predicate=FrozenMap(
            ObjectQuerySpec(
                zones=("battlefield",),
                types_all=("land",),
                controller="$actor",
                known_to_actor=True,
            ).to_dict()
        ),
    )
_ABILITY_ID = re.compile(r"^ab[1-9][0-9]*(?::typecycling-instance:[1-4])?$")
_ORDINARY_COST = r"(?:\{(?:0|[1-9]\d*|[WUBRGC])\})+"
_ORDINARY_CYCLING = re.compile(
    rf"^Cycling\s+(?P<cost>{_ORDINARY_COST})\.?$",
    re.IGNORECASE,
)
_VARIABLE_CYCLING_PATTERN = "|".join(re.escape(price) for price in sorted(VARIABLE_CYCLING_PRICES))
_VARIABLE_CYCLING = re.compile(rf"^Cycling\s+(?P<cost>{_VARIABLE_CYCLING_PATTERN})\.?$", re.IGNORECASE)
_TYPECYCLING_LABELS: dict[str, tuple[str, dict[str, list[str]]]] = {
    "basic land": (
        "basic land",
        {"types": ["land"], "supertypes": ["basic"]},
    ),
    "plains": (
        "Plains",
        {"types": ["land"], "subtypes_any": ["plains"]},
    ),
    "island": (
        "Island",
        {"types": ["land"], "subtypes_any": ["island"]},
    ),
    "swamp": (
        "Swamp",
        {"types": ["land"], "subtypes_any": ["swamp"]},
    ),
    "mountain": (
        "Mountain",
        {"types": ["land"], "subtypes_any": ["mountain"]},
    ),
    "forest": (
        "Forest",
        {"types": ["land"], "subtypes_any": ["forest"]},
    ),
    "artifact land": (
        "artifact land",
        {"types": ["artifact", "land"]},
    ),
    "wizard": ("Wizard", {"subtypes_any": ["wizard"]}),
    "sliver": ("Sliver", {"subtypes_any": ["sliver"]}),
    "halfling": ("Halfling", {"subtypes_any": ["halfling"]}),
}
_TYPECYCLING_LABEL_PATTERN = "|".join(re.escape(value) for value in _TYPECYCLING_LABELS)
PRINTED_CYCLING_KEYWORD_PATTERN = re.compile(rf"\b(?:{_TYPECYCLING_LABEL_PATTERN})?cycling\b", re.IGNORECASE)
FIXED_TYPECYCLING_KEYWORD = re.compile(
    rf"^(?:{_TYPECYCLING_LABEL_PATTERN})cycling\s+(?:\{{[^{{}}]+\}})+$", re.I,
)
_TYPECYCLING = re.compile(
    rf"^(?P<label>{_TYPECYCLING_LABEL_PATTERN})"
    rf"cycling\s+(?P<cost>{_ORDINARY_COST})\.?$",
    re.IGNORECASE,
)


class CyclingAbilityError(ValueError):
    """An ordinary Cycling descriptor is malformed or unsupported."""


def _exact_fields(
    value: Mapping[str, Any], expected: set[str], *, field: str
) -> None:
    missing = sorted(expected - set(value))
    unknown = sorted(set(value) - expected)
    if missing:
        raise CyclingAbilityError(
            f"{field} is missing required fields: {', '.join(missing)}"
        )
    if unknown:
        raise CyclingAbilityError(
            f"{field} has unknown fields: {', '.join(unknown)}"
        )


def _validate_fixed_mana_fields(
    *,
    ability_id: object,
    line_index: object,
    oracle_line: object,
    cost_text: object,
    mana_cost: object,
) -> FrozenMap:
    if (
        not isinstance(ability_id, str)
        or _ABILITY_ID.fullmatch(ability_id) is None
    ):
        raise CyclingAbilityError("Cycling ability ID requires a line identity and optional typecycling instance")
    if type(line_index) is not int or line_index < 0:
        raise CyclingAbilityError("Cycling ability line_index must be nonnegative")
    if ability_id.partition(":")[0] != f"ab{line_index + 1}":
        raise CyclingAbilityError("Cycling identity must match its printed line")
    if not isinstance(oracle_line, str) or not oracle_line:
        raise CyclingAbilityError("Cycling ability oracle_line must be nonempty")
    if (
        not isinstance(cost_text, str)
        or re.fullmatch(_ORDINARY_COST, cost_text, re.IGNORECASE) is None
    ):
        raise CyclingAbilityError(
            "Cycling cost must contain only fixed ordinary mana symbols"
        )
    if isinstance(mana_cost, FrozenMap):
        frozen = mana_cost
    elif isinstance(mana_cost, Mapping):
        frozen = FrozenMap(mana_cost)
    else:
        raise CyclingAbilityError("Cycling mana cost must be an object")
    mana = thaw_value(frozen)
    if set(mana) != set(MANA_COST_KEYS) or any(
        type(amount) is not int or amount < 0 for amount in mana.values()
    ):
        raise CyclingAbilityError(
            "Cycling mana cost must contain canonical nonnegative keys"
        )
    expected, complex_symbols = mana_cost_to_vector(cost_text)
    if complex_symbols or mana != expected:
        raise CyclingAbilityError(
            "Cycling mana cost does not match the printed cost"
        )
    return frozen


def _require_printed_cycling(spec: OrdinaryCyclingAbilitySpec | TypecyclingAbilitySpec) -> None:
    """Validate the same identity consumed by the native cost matcher and event dispatch."""
    from .compiler.oracle_source_text import without_parenthetical_reminder

    text = without_parenthetical_reminder(spec.oracle_line).strip()
    if isinstance(spec, TypecyclingAbilitySpec):
        match = _TYPECYCLING.fullmatch(text)
        if not match or match["label"].casefold() != spec.label.casefold():
            raise CyclingAbilityError("Typecycling selector must match its printed keyword")
    else:
        if ":" in spec.ability_id:
            raise CyclingAbilityError("Only typecycling has indexed keyword instances")
        if spec.cost_text in {"Pay 2 life", SACRIFICE_LAND_CYCLING_COST} or "/" in spec.cost_text:
            # The native composite-price grammar already validates the full line.
            return
        pattern = _VARIABLE_CYCLING if spec.announced_x_symbols is not None else _ORDINARY_CYCLING
        match = pattern.fullmatch(text)
    if not match or match["cost"].upper() != spec.cost_text.upper():
        raise CyclingAbilityError("Cycling price must match its printed keyword")


@dataclass(frozen=True, slots=True)
class CyclingCost:
    """CR 702.1a price slots. The fixed self-discard belongs to activation only."""

    text: str
    mana: FrozenMap
    announced_x_symbols: int | None
    life_payment: int
    mana_cost_options: tuple[Any, ...]


@dataclass(frozen=True, slots=True)
class CyclingActivation:
    """One hand-only self-discard cost for both cycling results (CR 702.29)."""

    spec: OrdinaryCyclingAbilitySpec | TypecyclingAbilitySpec

    def __post_init__(self) -> None:
        if not isinstance(self.spec, (OrdinaryCyclingAbilitySpec, TypecyclingAbilitySpec)):
            raise CyclingAbilityError("A cycling activation requires a validated keyword instance")

    @property
    def keyword_cost(self) -> CyclingCost:
        spec = self.spec
        options = ()
        if "/" in spec.cost_text:
            options = fixed_complex_activation_mana_options(spec.mana_cost, (spec.cost_text[1:-1],))
            if len(options) != 2:
                raise CyclingAbilityError("Hybrid Cycling requires both mana options")
        return CyclingCost(
            text=spec.cost_text,
            mana=spec.mana_cost,
            announced_x_symbols=spec.announced_x_symbols if isinstance(spec, OrdinaryCyclingAbilitySpec) else None,
            life_payment=2 if spec.cost_text == "Pay 2 life" else 0,
            mana_cost_options=options,
        )

    @property
    def handler_id(self) -> str:
        if isinstance(self.spec, TypecyclingAbilitySpec):
            return TYPECYCLING_HANDLER_ID
        if self.spec.announced_x_symbols is not None:
            return VARIABLE_CYCLING_HANDLER_ID
        return CYCLING_HANDLER_ID

    @property
    def event_kind(self) -> str:
        return {
            TYPECYCLING_HANDLER_ID: "typecycling",
            CYCLING_HANDLER_ID: "cycling",
            VARIABLE_CYCLING_HANDLER_ID: "variable_cycling",
        }[self.handler_id]

    def descriptor(self) -> dict[str, Any]:
        return {
            "handler_id": self.handler_id,
            "schema_version": 2 if self.handler_id == VARIABLE_CYCLING_HANDLER_ID else 1,
            "event": "activate",
            "ability": self.spec.to_dict(),
        }

    def to_activated_ability(self) -> Any:
        from .abilities import ActivatedAbility

        spec = self.spec
        price = self.keyword_cost
        cost_text = price.text
        if isinstance(spec, TypecyclingAbilitySpec):
            effect = (
                f"Search your library for a {spec.label} card, reveal it, "
                "put it into your hand, then shuffle."
            )
        else:
            effect = "Draw a card."
            if price.announced_x_symbols is not None:
                cost_text += ", Discard this card"
        return ActivatedAbility(
            ability_id=spec.ability_id,
            line_index=spec.line_index,
            oracle_line=spec.oracle_line,
            cost_text=cost_text,
            effect_text=effect,
            zones=("hand",),
            mana=thaw_value(price.mana),
            discard_source=True,
            announced_x_symbols=price.announced_x_symbols,
            mana_cost_options=price.mana_cost_options,
            life_payment=price.life_payment,
            choices=(_sacrifice_land_choice(),) if spec.cost_text == SACRIFICE_LAND_CYCLING_COST else (),
        )



@dataclass(frozen=True, slots=True)
class OrdinaryCyclingAbilitySpec:
    ability_id: str
    line_index: int
    oracle_line: str
    cost_text: str
    mana_cost: FrozenMap
    announced_x_symbols: int | None = None

    def __post_init__(self) -> None:
        fixed_price = self.cost_text
        if not isinstance(self.oracle_line, str) or not isinstance(self.cost_text, str):
            raise CyclingAbilityError("Cycling requires the printed line and its price")
        life = ActivationPriceCompiler.fixed_life_cycling_price(self.oracle_line)
        sacrifice = ActivationPriceCompiler.fixed_sacrifice_cycling_price(self.oracle_line)
        hybrid = ActivationPriceCompiler.hybrid_cycling_price(self.oracle_line)
        if (
            (life is not None) != (self.cost_text == "Pay 2 life")
            or (sacrifice is not None) != (self.cost_text == SACRIFICE_LAND_CYCLING_COST)
            or (hybrid != (self.cost_text if "/" in self.cost_text else None))
        ):
            raise CyclingAbilityError("Cycling price must match its printed life, sacrifice, or hybrid cost")
        if self.announced_x_symbols is not None:
            if (type(self.announced_x_symbols) is not int or self.announced_x_symbols != 1
                    or self.cost_text not in VARIABLE_CYCLING_PRICES):
                raise CyclingAbilityError("Variable Cycling requires its exact ordinary X and fixed mana")
            fixed_price = self.cost_text.removeprefix("{X}")
        elif life is not None or sacrifice is not None or hybrid is not None:
            # The fixed ordinary mana portion is empty for composite prices.
            fixed_price = "{0}"
        frozen = _validate_fixed_mana_fields(
            ability_id=self.ability_id,
            line_index=self.line_index,
            oracle_line=self.oracle_line,
            cost_text=fixed_price,
            mana_cost=self.mana_cost,
        )
        object.__setattr__(self, "mana_cost", frozen)
        _require_printed_cycling(self)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ability_id": self.ability_id,
            "line_index": self.line_index,
            "oracle_line": self.oracle_line,
            "cost_text": self.cost_text,
            "mana_cost": thaw_value(self.mana_cost),
            **({"announced_x_symbols": self.announced_x_symbols} if self.announced_x_symbols is not None else {}),
        }

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "OrdinaryCyclingAbilitySpec":
        _exact_fields(
            value,
            {
                "ability_id",
                "line_index",
                "oracle_line",
                "cost_text",
                "mana_cost",
            } | ({"announced_x_symbols"} if "announced_x_symbols" in value else set()),
            field="ordinary Cycling ability",
        )
        if "announced_x_symbols" in value and type(value["announced_x_symbols"]) is not int:
            raise CyclingAbilityError("Variable Cycling requires its integer X symbol count")
        if not all(
            isinstance(value[field], str)
            for field in ("ability_id", "oracle_line", "cost_text")
        ):
            raise CyclingAbilityError(
                "Cycling ability text fields must be strings"
            )
        mana_cost = value["mana_cost"]
        if not isinstance(mana_cost, Mapping):
            raise CyclingAbilityError("Cycling mana cost must be an object")
        return cls(
            ability_id=value["ability_id"],
            line_index=value["line_index"],
            oracle_line=value["oracle_line"],
            cost_text=value["cost_text"],
            mana_cost=FrozenMap(mana_cost),
            announced_x_symbols=value.get("announced_x_symbols"),
        )

    def to_activated_ability(self) -> Any:
        return CyclingActivation(self).to_activated_ability()


@dataclass(frozen=True, slots=True)
class TypecyclingAbilitySpec:
    ability_id: str
    line_index: int
    oracle_line: str
    cost_text: str
    mana_cost: FrozenMap
    label: str
    search_selector: FrozenMap

    def __post_init__(self) -> None:
        frozen_mana = _validate_fixed_mana_fields(
            ability_id=self.ability_id,
            line_index=self.line_index,
            oracle_line=self.oracle_line,
            cost_text=self.cost_text,
            mana_cost=self.mana_cost,
        )
        object.__setattr__(self, "mana_cost", frozen_mana)
        if not isinstance(self.label, str):
            raise CyclingAbilityError("Typecycling label must be a string")
        definition = _TYPECYCLING_LABELS.get(self.label.casefold())
        if definition is None:
            raise CyclingAbilityError("Typecycling label is unsupported")
        canonical_label, selector = definition
        object.__setattr__(self, "label", canonical_label)
        frozen_selector = (
            self.search_selector
            if isinstance(self.search_selector, FrozenMap)
            else FrozenMap(self.search_selector)
            if isinstance(self.search_selector, Mapping)
            else None
        )
        if frozen_selector is None or thaw_value(frozen_selector) != selector:
            raise CyclingAbilityError(
                "Typecycling selector does not match its printed label"
            )
        object.__setattr__(self, "search_selector", frozen_selector)
        _require_printed_cycling(self)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ability_id": self.ability_id,
            "line_index": self.line_index,
            "oracle_line": self.oracle_line,
            "cost_text": self.cost_text,
            "mana_cost": thaw_value(self.mana_cost),
            "label": self.label,
            "search_selector": thaw_value(self.search_selector),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "TypecyclingAbilitySpec":
        _exact_fields(
            value,
            {
                "ability_id",
                "line_index",
                "oracle_line",
                "cost_text",
                "mana_cost",
                "label",
                "search_selector",
            },
            field="Typecycling ability",
        )
        for field in ("ability_id", "oracle_line", "cost_text", "label"):
            if not isinstance(value[field], str):
                raise CyclingAbilityError(
                    "Typecycling ability text fields must be strings"
                )
        if not isinstance(value["mana_cost"], Mapping):
            raise CyclingAbilityError("Cycling mana cost must be an object")
        if not isinstance(value["search_selector"], Mapping):
            raise CyclingAbilityError("Typecycling selector must be an object")
        return cls(
            ability_id=value["ability_id"],
            line_index=value["line_index"],
            oracle_line=value["oracle_line"],
            cost_text=value["cost_text"],
            mana_cost=FrozenMap(value["mana_cost"]),
            label=value["label"],
            search_selector=FrozenMap(value["search_selector"]),
        )

    def to_activated_ability(self) -> Any:
        return CyclingActivation(self).to_activated_ability()

    def search_effect(self) -> dict[str, Any]:
        return {
            "op": "search",
            "zone": "library",
            "selector": thaw_value(self.search_selector),
            "count": {"minimum": 1, "maximum": 1},
            "destination": "hand",
            "reveal": True,
            "shuffle_after": True,
        }


def compile_ordinary_cycling_ability(
    *,
    material_line: str,
    oracle_line: str,
    line_index: int,
) -> OrdinaryCyclingAbilitySpec | None:
    """Compile one closed fixed-mana Cycling line or return ``None``."""

    variable = _VARIABLE_CYCLING.fullmatch(material_line.strip())
    match = variable or _ORDINARY_CYCLING.fullmatch(material_line.strip())
    if match is None and ActivationPriceCompiler.fixed_life_cycling_price(oracle_line) == 2:
        if material_line.strip() != "Cycling—Pay 2 life.":
            return None
        cost_text = "Pay 2 life"
        fixed_price = "{0}"
    elif (
        match is None
        and ActivationPriceCompiler.fixed_sacrifice_cycling_price(oracle_line)
        == SACRIFICE_LAND_CYCLING_COST
    ):
        if material_line.strip() != "Cycling—Sacrifice a land.":
            return None
        cost_text = SACRIFICE_LAND_CYCLING_COST
        fixed_price = "{0}"
    elif match is None:
        cost_text = ActivationPriceCompiler.hybrid_cycling_price(oracle_line)
        if cost_text is None or material_line.strip() != f"Cycling {cost_text}":
            return None
        fixed_price = "{0}"
    else:
        cost_text = match.group("cost").upper()
        fixed_price = cost_text.removeprefix("{X}") if variable else cost_text
    mana_cost, complex_symbols = mana_cost_to_vector(fixed_price)
    if complex_symbols:
        return None
    return OrdinaryCyclingAbilitySpec(
        ability_id=f"ab{line_index + 1}",
        line_index=line_index,
        oracle_line=oracle_line,
        cost_text=cost_text,
        mana_cost=FrozenMap(mana_cost),
        announced_x_symbols=1 if variable else None,
    )


def compile_typecycling_ability(
    *,
    material_line: str,
    oracle_line: str,
    line_index: int,
) -> TypecyclingAbilitySpec | None:
    """Compile one closed fixed-mana Typecycling line or return ``None``."""

    match = _TYPECYCLING.fullmatch(material_line.strip())
    if match is None:
        return None
    definition = _TYPECYCLING_LABELS[match.group("label").casefold()]
    cost_text = match.group("cost").upper()
    mana_cost, complex_symbols = mana_cost_to_vector(cost_text)
    if complex_symbols:
        return None
    return TypecyclingAbilitySpec(
        ability_id=f"ab{line_index + 1}",
        line_index=line_index,
        oracle_line=oracle_line,
        cost_text=cost_text,
        mana_cost=FrozenMap(mana_cost),
        label=definition[0],
        search_selector=FrozenMap(definition[1]),
    )


def ordinary_cycling_handler_descriptor(
    spec: OrdinaryCyclingAbilitySpec,
) -> dict[str, Any]:
    return CyclingActivation(spec).descriptor()


def typecycling_handler_descriptor(
    spec: TypecyclingAbilitySpec,
) -> dict[str, Any]:
    return CyclingActivation(spec).descriptor()


__all__ = [
    "CYCLING_HANDLER_ID",
    "CYCLING_MECHANIC_ID",
    "SACRIFICE_LAND_CYCLING_CAPABILITY",
    "SACRIFICE_LAND_CYCLING_COST",
    "TYPECYCLING_HANDLER_ID",
    "CyclingActivation",
    "CyclingCost",
    "CyclingAbilityError",
    "OrdinaryCyclingAbilitySpec",
    "TypecyclingAbilitySpec",
    "compile_ordinary_cycling_ability",
    "compile_typecycling_ability",
    "ordinary_cycling_handler_descriptor",
    "typecycling_handler_descriptor",
]
