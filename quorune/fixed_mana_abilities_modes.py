from __future__ import annotations

"""Pure models, constants, mode parsers, and eligibility predicates for fixed mana abilities."""

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations, combinations_with_replacement
import re
from typing import Any, Callable, Mapping

from .activation_condition_model import (
    ActivationConditionKind,
    activation_restriction_spec,
)
from .activation_mana_cost import ActivationManaCostOption
from .activation_usage import ActivationLimit
from .fixed_mana_results import LOSE_LIFE_ALL
from .mana_restriction_model import (
    canonical_mana_spend_restriction,
    valid_mana_ability_spend_restriction,
)
from .mana_restrictions import legacy_mana_spend_restriction_for_tail
from .native_rules import native
from .replacement.immutable import FrozenMap
from .rules.forage_mana import forage_mana_modes
from .util import normalize_mana_bundle


_DISTINCT_COLOR_PAIR_TEXT = "add two mana of different colors."
MANA_KEYS = ("W", "U", "B", "R", "G", "C")
MANA_COST_KEYS = ("GENERIC", *MANA_KEYS)
PAID_DISTINCT_PLANESWALKER_MANA_CAPABILITY = "mana.activated.paid_distinct_planeswalker_colors"
PLANESWALKER_CAST_MANA_RESTRICTION = canonical_mana_spend_restriction((("spell", "types_any", ("planeswalker",)),))
FIXED_MANA_HANDLER_ID = "ability.activated.mana.fixed-output.v1"
FIXED_MANA_RESULT_HANDLER_ID = "ability.activated.mana.fixed-result.v2"
HAND_EXILE_MANA_HANDLER_ID = "ability.activated.mana.hand-exile-source.v6"
HAND_EXILE_MANA_CAPABILITY = "mana.activated.hand_exile_source"
HAND_EXILE_MANA_COSTS = frozenset({"exile this card from your hand", "exile this creature from your hand"})
HAND_EXILE_MANA_RULES = ("113.6j", "118.3c", "400.2", "406.3", "601.2g", "602.2a", "605.1a", "605.3a", "605.3b")
LUCK_COUNTER_MANA_HANDLER_ID = "ability.activated.mana.luck-counter-color.v5"
LUCK_COUNTER_MANA_CAPABILITY = "mana.activated.luck_counter_color_choice"
LUCK_COUNTER_MANA_OUTPUT = "source_luck_counter_color_choice"
FIXED_MANA_SELECTED_COST_HANDLER_ID = "ability.activated.mana.selected-cost.v3"
FIXED_MANA_SPEND_RULE_HANDLER_ID = "ability.activated.mana.spend-rule.v4"
FIXED_MANA_HANDLER_CAPABILITIES = (
    "mana.activated.fixed_output",
    "mana.activated.restricted_fixed_output",
)
_ABILITY_ID = re.compile(r"^ab[1-9][0-9]*$")
_SYMBOL_GROUP = re.compile(r"(?:\{[WUBRGC]\})+")
_ANY_COLOR = re.compile(
    r"^Add (?P<count>one|two|three) mana of any one color\.$",
    re.IGNORECASE,
)
_SPEND_RESTRICTION_MARKERS = (
    " Spend this mana only to ",
    " This mana can't be spent to ",
)


class FixedManaAbilityError(ValueError):
    """A fixed-output mana descriptor is malformed or unsupported."""


def _selected_mana_choice_is_closed(choice):
    if choice.kind == "discard_one":
        from .activation_cost_choice import CostChoice
        from .object_predicate import ObjectQuerySpec

        hand = ObjectQuerySpec(zones=("hand",), owner="$actor", known_to_actor=True)
        return choice == CostChoice(kind="discard_one", zone="hand", predicate=FrozenMap(hand.to_dict()))
    return (
        choice.kind == "sacrifice_one" and choice.count == 1 and choice.fixed_zone_change_cost() is not None
        or choice.kind == "tap" and choice.fixed_tap_cost() is not None
    )


def _exact_fields(
    value: Mapping[str, Any], expected: set[str], *, field: str
) -> None:
    actual = set(value)
    missing = sorted(expected - actual)
    unknown = sorted(actual - expected)
    if missing:
        raise FixedManaAbilityError(
            f"{field} is missing required fields: {', '.join(missing)}"
        )
    if unknown:
        raise FixedManaAbilityError(
            f"{field} has unknown fields: {', '.join(unknown)}"
        )


@dataclass(frozen=True, slots=True)
class FixedManaMode:
    white: int = 0
    blue: int = 0
    black: int = 0
    red: int = 0
    green: int = 0
    colorless: int = 0

    def __post_init__(self) -> None:
        values = tuple(self.bundle.values())
        if any(type(value) is not int or value < 0 for value in values):
            raise FixedManaAbilityError(
                "Fixed mana output amounts must be nonnegative integers"
            )
        if not sum(values):
            raise FixedManaAbilityError(
                "A fixed mana output mode must add at least one mana"
            )

    @property
    def bundle(self) -> dict[str, int]:
        return {
            "W": self.white,
            "U": self.blue,
            "B": self.black,
            "R": self.red,
            "G": self.green,
            "C": self.colorless,
        }

    @classmethod
    def from_bundle(cls, value: Mapping[str, Any]) -> "FixedManaMode":
        unknown = sorted(
            repr(key) for key in value if key not in MANA_KEYS
        )
        if unknown:
            raise FixedManaAbilityError(
                "Fixed mana output has unknown symbols: "
                + ", ".join(unknown)
            )
        if any(
            type(amount) is not int or amount < 0
            for amount in value.values()
        ):
            raise FixedManaAbilityError(
                "Fixed mana output amounts must be nonnegative integers"
            )
        bundle = normalize_mana_bundle(value)
        return cls(
            white=bundle["W"],
            blue=bundle["U"],
            black=bundle["B"],
            red=bundle["R"],
            green=bundle["G"],
            colorless=bundle["C"],
        )

    def to_dict(self) -> dict[str, Any]:
        return {"bundle": self.bundle}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "FixedManaMode":
        _exact_fields(value, {"bundle"}, field="fixed mana mode")
        bundle = value["bundle"]
        if not isinstance(bundle, Mapping) or set(bundle) != set(MANA_KEYS):
            raise FixedManaAbilityError(
                "Fixed mana mode bundle must contain exactly W, U, B, R, G, C"
            )
        return cls.from_bundle(bundle)


def _fixed_hybrid_filter_modes(options, modes) -> bool:
    if not isinstance(options, tuple) or not isinstance(modes, tuple) or len(options) != 2 or len(modes) != 3:
        return False
    colors = []
    for option in options:
        if not isinstance(option, ActivationManaCostOption) or option.life_payment or option.snow_payment:
            return False
        entries = [(color, amount) for color, amount in option.requirements.items() if amount]
        if len(entries) != 1 or entries[0][0] not in "WUBRG" or entries[0][1] != 1:
            return False
        colors.append(entries[0][0])
    left, right = colors
    if left == right or len({option.option_id for option in options}) != 2:
        return False
    expected = ({left: 2}, {left: 1, right: 1}, {right: 2})
    return all(isinstance(mode, FixedManaMode) for mode in modes) and all(
        any(mode.bundle == normalize_mana_bundle(bundle) for mode in modes) for bundle in expected
    )


def supports_hybrid_filter_price(ability, options, modes) -> bool:
    return (
        ability.mana_ability and ability.tap_source and ability.zones == ("battlefield",)
        and not any((
            sum(ability.mana.values()), ability.untap_source, ability.sacrifice_source,
            ability.exile_source, ability.discard_source, ability.life_payment, ability.energy_payment,
            ability.random_discard_payment, ability.choices, ability.sorcery_speed, ability.activation_limit,
            ability.activation_conditions, ability.mana_spend_restriction, ability.fixed_mana_result,
            ability.source_counter_removal_cost, ability.loyalty_delta is not None, ability.target_schema,
            ability.generic_reduction_per_legendary_creature, ability.uncompiled_costs,
        ))
        and _fixed_hybrid_filter_modes(options, modes)
    )


def supports_fixed_mana_price(ability) -> bool:
    """Admit ordinary fixed-mana-cost tap mana abilities (e.g., Signets, Odyssey filters)."""
    return bool(
        ability.mana_ability
        and ability.tap_source
        and ability.zones == ("battlefield",)
        and sum(ability.mana.values()) > 0
        and ability.fixed_mana_outputs
        and not any((
            ability.complex_symbols,
            ability.uncompiled_costs,
            ability.ticket_payment,
            ability.energy_payment,
            ability.sorcery_speed,
            ability.activation_limit is not None,
            ability.source_counter_removal_cost is not None,
            ability.source_counter_placement_cost is not None,
            ability.loyalty_delta is not None,
            ability.choices,
            ability.target_schema,
            ability.sacrifice_source,
            ability.exile_source,
            ability.discard_source,
            ability.random_discard_payment,
            ability.untap_source,
            ability.exert_source,
            ability.mana_cost_options,
            ability.announced_x_symbols,
            ability.generic_reduction_per_legendary_creature,
            ability.linked_exile_mana_value,
            ability.variable_colored_reveal_price,
            ability.waterbend,
            ability.forecast,
            ability.source_hand_return,
            ability.source_library_bottom,
            ability.announced_energy_reanimation,
            ability.granting_attachment_payment,
            ability.exile_library_top,
            ability.mill_library_cost,
            ability.discard_hand,
            ability.activation_conditions,
            ability.mana_spend_restriction,
            ability.fixed_mana_result,
        ))
    )


def _symbol_bundle(text: str) -> FixedManaMode:
    bundle = {key: 0 for key in MANA_KEYS}
    for symbol in re.findall(r"\{([WUBRGC])\}", text.upper()):
        bundle[symbol] += 1
    return FixedManaMode.from_bundle(bundle)


@lru_cache(maxsize=4)
def _colored_mana_modes(count: int) -> tuple[FixedManaMode, ...]:
    return tuple(
        FixedManaMode.from_bundle(Counter(colors))
        for colors in combinations_with_replacement("WUBRG", count)
    )


def _parse_specified_color_combination(text: str) -> tuple[FixedManaMode, ...] | None:
    match = re.fullmatch(
        r"Add (?P<count>two|three) mana in any combination of \{(?P<first>[WUBRG])\}"
        r"(?:, \{(?P<middle>[WUBRG])\},)? and/or \{(?P<last>[WUBRG])\}\.",
        text,
        re.IGNORECASE,
    )
    if match is None:
        return None
    colors = tuple(match[key].upper() for key in ("first", "middle", "last") if match[key])
    if len(colors) != len(set(colors)):
        return None
    count = 2 if match["count"].casefold() == "two" else 3
    return tuple(
        FixedManaMode.from_bundle(Counter(bundle))
        for bundle in combinations_with_replacement(colors, count)
    )


def _parse_fixed_mana_modes(
    effect_text: str,
    *,
    five_color_fn: Callable[[], tuple[FixedManaMode, ...]] | None = None,
    specified_color_fn: Callable[[str], tuple[FixedManaMode, ...] | None] | None = None,
    symbol_bundle_fn: Callable[[str], FixedManaMode] | None = None,
) -> tuple[FixedManaMode, ...] | None:
    text = " ".join(effect_text.split())
    if text.casefold() == _DISTINCT_COLOR_PAIR_TEXT:
        return distinct_color_pair_modes()
    if text.casefold() == "add two mana in any combination of colors.":
        return forage_mana_modes()
    if text.casefold() == "add one mana of any color.":
        return _colored_mana_modes(1)
    if text.casefold() == "add three mana in any combination of colors.":
        return _colored_mana_modes(3)
    if text.casefold() == "add four mana in any combination of colors.":
        return _colored_mana_modes(4)
    if text.casefold() == "add one mana of any type.":
        return tuple(
            FixedManaMode.from_bundle({color: 1}) for color in "WUBRGC"
        )
    if text.casefold() == "add five mana in any combination of colors.":
        return _colored_mana_modes(5) if five_color_fn is None else five_color_fn()
    spec_fn = _parse_specified_color_combination if specified_color_fn is None else specified_color_fn
    if combination := spec_fn(text):
        return combination
    any_color = _ANY_COLOR.fullmatch(text)
    if any_color is not None:
        count = {"one": 1, "two": 2, "three": 3}[
            any_color.group("count").casefold()
        ]
        return tuple(
            FixedManaMode.from_bundle({color: count}) for color in "WUBRG"
        )
    six_of_one_color = re.fullmatch(r"Add six \{(?P<color>[WUBRGC])\}\.", text, re.IGNORECASE)
    if six_of_one_color is not None:
        return (FixedManaMode.from_bundle({six_of_one_color["color"].upper(): 6}),)
    symbols = re.fullmatch(r"Add (?P<body>.+)\.", text, re.IGNORECASE)
    if symbols is None:
        return None
    body = symbols.group("body")
    if "," in body or re.search(r"\s+or\s+", body, re.IGNORECASE):
        groups = tuple(
            part.strip()
            for part in re.split(r"\s*,\s*(?:or\s+)?|\s+or\s+", body)
            if part.strip()
        )
    else:
        groups = (body,)
    if not groups or any(_SYMBOL_GROUP.fullmatch(group) is None for group in groups):
        return None
    bundle_fn = _symbol_bundle if symbol_bundle_fn is None else symbol_bundle_fn
    modes = tuple(bundle_fn(group) for group in groups)
    return modes if len(modes) == len({tuple(mode.bundle.items()) for mode in modes}) else None


@lru_cache(maxsize=1)
def distinct_color_pair_modes() -> tuple[FixedManaMode, ...]:
    return tuple(FixedManaMode.from_bundle(dict.fromkeys(pair, 1)) for pair in combinations("WUBRG", 2))


def _supports_paid_color_filter(ability, *, generic, outputs, restriction):
    return (
        ability.mana_ability and ability.compiled_cost and ability.zones == ("battlefield",)
        and ability.tap_source and dict(ability.mana) == {"GENERIC": generic, **dict.fromkeys(MANA_KEYS, 0)}
        and ability.loyalty_delta is None and ability.target_schema is None
        and not any((
            ability.untap_source, ability.sacrifice_source, ability.discard_source, ability.exile_source,
            ability.life_payment, ability.energy_payment, ability.random_discard_payment,
            ability.choices, ability.activation_limit, ability.activation_conditions,
            ability.mana_cost_options, ability.source_counter_removal_cost, ability.source_counter_placement_cost,
            ability.sorcery_speed, ability.generic_reduction_per_legendary_creature, ability.fixed_mana_result,
        ))
        and ability.mana_spend_restriction == restriction
        and ability.fixed_mana_outputs == outputs
    )


def supports_paid_five_color_combination(ability: Any) -> bool:
    """Admit only complete four- or five-mana conversions across all five colors."""
    amount = ability.mana.get("GENERIC")
    return type(amount) is int and amount in (4, 5) and _supports_paid_color_filter(
        ability, generic=amount, outputs=_colored_mana_modes(amount), restriction=None,
    )


def supports_paid_distinct_planeswalker_mana(ability: Any) -> bool:
    """Admit the one-generic tap conversion for planeswalker spells."""
    return _supports_paid_color_filter(
        ability, generic=1, outputs=distinct_color_pair_modes(), restriction=PLANESWALKER_CAST_MANA_RESTRICTION,
    )


def _distinct_source(ability: Any, *, sacrifice: bool) -> bool:
    from .abilities import ActivatedAbility

    if ability.sacrifice_source != sacrifice or ability.fixed_mana_outputs != distinct_color_pair_modes():
        return False
    price = native.distinct_color_source_price(ability.cost_text, " ".join(ability.effect_text.split()))
    if price is None or price[1] != sacrifice:
        return False
    return ability == ActivatedAbility(
        ability_id=ability.ability_id,
        line_index=ability.line_index,
        oracle_line=ability.oracle_line,
        cost_text=ability.cost_text,
        effect_text=ability.effect_text,
        zones=("battlefield",),
        mana={**dict.fromkeys(MANA_COST_KEYS, 0), "GENERIC": price[0]},
        sacrifice_source=sacrifice,
        tap_source=True,
        mana_ability=True,
        fixed_mana_outputs=distinct_color_pair_modes(),
        builtin_semantic_key=ability.builtin_semantic_key,
    )


def supports_tap_only_distinct_color_mana(ability: Any) -> bool:
    return _distinct_source(ability, sacrifice=False)


def supports_sacrifice_distinct_color_mana(ability: Any) -> bool:
    return _distinct_source(ability, sacrifice=True)


def _restricted_modes_are_closed(
    restriction: str | None,
    modes: tuple[FixedManaMode, ...],
) -> bool:
    del modes
    if restriction is None:
        return True
    return valid_mana_ability_spend_restriction(restriction)


def _without_activation_restriction(ability: Any, effect_text: str, *, source_name="") -> str | None:
    marker = " Activate only "
    if marker not in effect_text:
        return effect_text
    base, tail = effect_text.rsplit(marker, 1)
    restriction = activation_restriction_spec(tail, source_name=source_name)
    if (
        restriction is None
        or restriction.sorcery_speed != bool(ability.sorcery_speed)
        or restriction.activation_limit != ability.activation_limit
        or restriction.conditions != tuple(ability.activation_conditions)
    ):
        return None
    return base.strip()


def _without_spend_restriction(
    effect_text: str,
    restriction: str | None,
) -> str | None:
    markers = tuple(
        value for value in _SPEND_RESTRICTION_MARKERS if value in effect_text
    )
    if not markers:
        return effect_text if restriction is None else None
    if (
        len(markers) != 1
        or effect_text.count(markers[0]) != 1
        or restriction is None
    ):
        return None
    marker = markers[0]
    base, tail = effect_text.split(marker, 1)
    if not restriction.startswith("mana-restriction-v1|"):
        if legacy_mana_spend_restriction_for_tail(marker, tail) != restriction:
            return None
    return base.strip()


def _supported_activation_constraints(ability: Any) -> bool:
    if ability.activation_limit not in {
        None,
        ActivationLimit.ONCE_PER_TURN,
        ActivationLimit.EXHAUST_ONCE,
    }:
        return False
    conditions = tuple(ability.activation_conditions)
    if not conditions:
        return True
    return all(condition.kind is not ActivationConditionKind.UNSUPPORTED for condition in conditions)


def _luck_counter_color_output(ability, effect: str, source_name: str) -> bool:
    if (
        not ability.tap_source or any(ability.mana.values())
        or any((
            ability.sacrifice_source, ability.life_payment, ability.choices,
            ability.activation_limit, ability.activation_conditions, ability.mana_cost_options,
            ability.source_counter_removal_cost, ability.mana_spend_restriction,
        ))
    ):
        return False
    head = effect[:12]
    if head.isascii() and head.lower() != "add {c}. if ":
        return False
    from .rules.source_references import SourceReferenceSpec

    named = "|" + SourceReferenceSpec(source_name).regex_pattern if source_name else ""
    pattern = (
        rf"Add \{{C\}}\. If (?:this (?:land|permanent){named}) has a luck counter on it, "
        r"instead add one mana of any color\."
    )
    return bool(re.fullmatch(pattern, effect, re.I))


def is_hand_exile_mana_text(cost_text: str, effect_text: str) -> bool:
    return (
        cost_text.casefold() in HAND_EXILE_MANA_COSTS
        and re.fullmatch(r"Add \{[WUBRGC]\}\.", effect_text, re.IGNORECASE) is not None
    )


def _life_modes_match(result, modes):
    if result.kind == LOSE_LIFE_ALL:
        return modes == _parse_fixed_mana_modes("Add one mana of any color.")
    if result.schema_version == 3:
        return len(modes) == 1
    printed = native.conditional_mana_life_output(result.schema_version, result.amount)
    return printed is not None and modes == _parse_fixed_mana_modes(printed)
