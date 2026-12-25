from __future__ import annotations

"""Closed mana amounts produced from existing public values.

The descriptor uses existing public quantity producers and closed color choices;
cost and gameplay admission remain separately capability gated.
"""

from . import regex_working_set as re

from ..characteristic_fragments import (
    CharacteristicQuantityScope,
    CharacteristicQuantitySpec,
)
from ..abilities import _mana_spend_restriction
from ..rules.source_references import SourceReferenceSpec
from ..scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec
from .query_characteristic_templates import (
    query_characteristic_quantity,
    query_characteristic_value,
)
from .scalar_effect_amounts import _HISTORY
from .live_battlefield_quantities import resolution_quantity
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number


from ..public_quantity_mana_model import (
    CHOSEN_DEVOTION_MANA_VERSION, CHOSEN_SUBTYPE_QUANTITY_MANA_VERSION,
    CONTROLLED_LAND_SUBTYPE_PAIR_MANA_VERSION, ControlledLandSubtypePairManaAmount,
    CONTROLLED_CREATURE_THRESHOLD_MANA_VERSION, ControlledCreatureThresholdManaAmount,
    CONTROLLED_CREATURE_POWER_MANA_VERSION, TAP_DEVOTION_MANA_VERSION,
    chosen_devotion_mana_count,
    PublicQuantityManaOutput as PublicQuantityManaTemplate,
    chosen_subtype_quantity_mana_count,
)


def _amount(value: str, *, source_name: str, count: bool):
    normalized = " ".join(value.rstrip(".").split())
    if count:
        from ..native_rules import native

        normalized = (native.native_mana_power_count(normalized)
                      or native.native_mana_history_count(normalized) or normalized)
    quantity = (query_characteristic_quantity(normalized, source_name=source_name, definition_extensions=True)
        if count else query_characteristic_value(normalized, source_name=source_name))
    if quantity is not None:
        try:
            PublicQuantityManaTemplate('fixed', ('G',), quantity)
        except ValueError:
            quantity = None
    if quantity is None:
        quantity = resolution_quantity(normalized, source_name=source_name, complete_value=not count)
    if quantity is not None:
        return quantity
    from .public_characteristic_aggregates import public_characteristic_aggregate
    aggregate=public_characteristic_aggregate(normalized)
    if aggregate is not None:return aggregate
    counter = re.fullmatch(
        r"(?:the number of )?(?P<counter>[A-Za-z0-9+/-]+) counters? on "
        r"(?P<source>.+)", normalized, re.IGNORECASE,
    )
    if counter is not None and (
        re.fullmatch(r"this (?:creature|artifact|land|enchantment|permanent)", counter["source"], re.I)
        or SourceReferenceSpec(source_name).matches(counter["source"])
    ):
        return CharacteristicQuantitySpec(
            scope=CharacteristicQuantityScope.SOURCE_COUNTER,
            counter_name=counter["counter"],
        )
    scalar = re.fullmatch(r"(?P<source>.+?)['’]s (?P<field>power|toughness)", normalized, re.I)
    if scalar is not None and (
        re.fullmatch(r"this (?:creature|artifact|land|enchantment|permanent)", scalar["source"], re.I)
        or SourceReferenceSpec(source_name).matches(scalar["source"])
    ):
        return ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, characteristic=scalar["field"].lower())
    history = _HISTORY.get(normalized.casefold())
    if history is not None:
        return ScalarEffectAmountSpec(ScalarAmountOrigin.HISTORY, history_fact=history)
    return None


def chosen_devotion_mana_template(text: str, *, tap_only: bool = False) -> PublicQuantityManaTemplate | None:
    if " ".join(text.strip().split()).casefold() != (
        "choose a color. add an amount of mana of that color equal to your devotion to that color."
    ):
        return None
    return PublicQuantityManaTemplate(
        "choose_one", tuple(sorted("WUBRG")), chosen_devotion_mana_count(),
        schema_version=TAP_DEVOTION_MANA_VERSION if tap_only else CHOSEN_DEVOTION_MANA_VERSION,
    )


def chosen_subtype_mana_template(text: str) -> PublicQuantityManaTemplate | None:
    if " ".join(text.strip().split()).casefold() != (
        "choose a color. add an amount of mana of that color equal to "
        "the number of creatures you control of the chosen type."
    ):
        return None
    return PublicQuantityManaTemplate(
        "choose_one", tuple(sorted("WUBRG")), chosen_subtype_quantity_mana_count(),
        schema_version=CHOSEN_SUBTYPE_QUANTITY_MANA_VERSION,
    )


def controlled_land_subtype_pair_mana_template(text: str) -> PublicQuantityManaTemplate | None:
    match = re.fullmatch(
        r"Add \{C\}\. If you control an Urza['’]s (?P<first>Mine|Power-Plant|Tower) "
        r"and an Urza['’]s (?P<second>Mine|Power-Plant|Tower), add (?P<enhanced>(?:\{C\}){2,3}) instead\.",
        " ".join(text.split()), re.I,
    )
    if match is None:
        return None
    types = tuple(sorted((match["first"].casefold(), match["second"].casefold())))
    if types[0] == types[1]:
        return None
    return PublicQuantityManaTemplate(
        "fixed", ("C",), ControlledLandSubtypePairManaAmount(types, match["enhanced"].count("{")),
        schema_version=CONTROLLED_LAND_SUBTYPE_PAIR_MANA_VERSION,
    )


def controlled_creature_threshold_mana_template(text: str) -> PublicQuantityManaTemplate | None:
    match = re.fullmatch(
        rf"Add \{{(?P<color>[WUBRGC])\}}\. If you control (?P<minimum>{FIXED_COUNT_PATTERN}) or more "
        r"creatures, add \{(?P=color)\}\{(?P=color)\} instead\.",
        " ".join(text.split()), re.I,
    )
    if match is None:
        return None
    minimum = fixed_number(match["minimum"])
    if not 1 <= minimum <= 10:
        return None
    return PublicQuantityManaTemplate("fixed", (match["color"].upper(),), ControlledCreatureThresholdManaAmount(minimum),
                                      schema_version=CONTROLLED_CREATURE_THRESHOLD_MANA_VERSION)


def controlled_creature_power_mana_template(text: str, *, source_name: str) -> PublicQuantityManaTemplate | None:
    from ..native_rules import native
    native_controlled_power_mana = native.native_controlled_power_mana

    result = native_controlled_power_mana(" ".join(text.split()))
    if result is None:
        return None
    minimum, fixed = result
    quantity = resolution_quantity(
        f"creature you control with power {minimum} or greater", source_name=source_name,
    )
    if quantity is None:
        return None
    return PublicQuantityManaTemplate(
        "fixed" if fixed else "choose_one", (fixed,) if fixed else tuple(sorted("WUBRG")), quantity,
        schema_version=CONTROLLED_CREATURE_POWER_MANA_VERSION,
    )


def public_board_mana_template(text: str) -> PublicQuantityManaTemplate | None:
    from ..native_rules import native
    from ..public_quantity_mana_model import PublicBoardManaAmount, PUBLIC_BOARD_MANA_VERSION

    operands = native.native_board_mana_clause(text)
    if operands is None:
        return None
    fact, names = operands
    amount = PublicBoardManaAmount(fact, tuple(names))
    return PublicQuantityManaTemplate(amount.selection, amount.colors, amount, schema_version=PUBLIC_BOARD_MANA_VERSION)


def public_quantity_mana_template(text: str, *, source_name: str) -> PublicQuantityManaTemplate | None:
    """Consume one whole mana instruction, with no linked or conditional tail."""
    body = text.strip()
    restriction = None
    for marker in (". Spend this mana only to ", ". Spend this mana only on "):
        if marker in body:
            body, _tail = body.split(marker, 1)
            restriction = _mana_spend_restriction(text)
            if restriction is None:
                return None
            body += "."
            break
    fixed = re.fullmatch(r"Add \{(?P<color>[WUBRGC])\} for each (?P<amount>.+?)\.", body, re.I)
    chosen_count = re.fullmatch(r'Choose a color\. Add one mana of that color for each (?P<amount>.+?)\.', body, re.I)
    equal = re.fullmatch(r"Add an amount of \{(?P<color>[WUBRGC])\} equal to (?P<amount>.+?)\.", body, re.I)
    variable = re.fullmatch(
        r"Add X mana (?P<selection>of any one color|in any combination of colors|"
        r"in any combination of (?P<colors>(?:\{[WUBRG]\})(?: and/or \{[WUBRG]\})?)), "
        r"where X is (?P<amount>.+?)\.", body, re.I,
    )
    match = fixed or chosen_count or equal or variable
    if match is None:
        return None
    amount = _amount(match["amount"], source_name=source_name, count=fixed is not None or chosen_count is not None)
    if amount is None:
        return None
    if chosen_count is not None:
        selection, colors = 'choose_one', tuple(sorted('WUBRG'))
    elif variable is None:
        selection = "fixed"
        colors = (match["color"].upper(),)
    else:
        selection = "choose_one" if variable["selection"].casefold() == "of any one color" else "combination"
        colors = tuple(sorted(set(re.findall(r"\{([WUBRG])\}", variable["colors"].upper())))) if variable["colors"] else tuple(sorted("WUBRG"))
    try:
        return PublicQuantityManaTemplate(selection, colors, amount, restriction)
    except (TypeError, ValueError):
        return None
