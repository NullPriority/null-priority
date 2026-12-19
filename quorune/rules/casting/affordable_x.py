"""Announced-X affordability through normal cast price owners."""

from __future__ import annotations

from collections.abc import Collection
import copy
from typing import Any, Mapping, Sequence, TYPE_CHECKING
from ...printed_mana_cost_model import cast_snow_payment_kwargs
from .colored_hand_credit import HAND_CREDIT_AMOUNT

if TYPE_CHECKING:
    from .costs import CastCostHost


def quoted_printed_x_price(host, card, option, response):
    """Keep the exact base and surcharges behind a composed X quote."""
    from ...harmonize import FINGERPRINT as HARMONIZE_FINGERPRINT
    from ...kicker import POSITIVE_GENERIC_KICKER_X
    from ...cast_lifecycles import GRANTED_ESCAPE_USE_FIELD
    from ...semantic_runtime.battlefield_blitz import GRANTED_BLITZ_FIELD
    from ...phasing_model import has_announced_phase_out_targets
    from ..announced_mana_value_target import ANNOUNCED_MANA_VALUE_LIMIT
    from ..multikicker_target_shapes import TARGET_FIELD as MULTIKICKER_TARGET_FIELD
    from .spell_text import CAST_TEXT_FRAMES

    spliced_phasing = CAST_TEXT_FRAMES in option and has_announced_phase_out_targets(option.get("effects", ()))
    kicker_x = option.get(POSITIVE_GENERIC_KICKER_X)
    granted_escape = GRANTED_ESCAPE_USE_FIELD in option
    granted_blitz = option.get(GRANTED_BLITZ_FIELD)
    variable_bestow = option.get("id") == "bestow" and bool(option.get("x_symbols"))
    if (
        kicker_x is None and not option.get(ANNOUNCED_MANA_VALUE_LIMIT)
        and option.get("id") != "miracle"
        and not variable_bestow
        and not (spliced_phasing or granted_escape or granted_blitz or HARMONIZE_FINGERPRINT in option
                 or MULTIKICKER_TARGET_FIELD in option)
    ):
        return None

    units = int(option["x_symbols"]) if variable_bestow else 1
    if spliced_phasing or granted_escape or granted_blitz:
        from ...util import parse_mana_symbols
        from .face_queries import current_printed_cast_mana_cost

        record = host.card_record(card)
        if record is None:
            return None
        units = parse_mana_symbols(current_printed_cast_mana_cost(host, card, record)).count("X")
        if not units:
            return None
    requirements = dict(option["base_requirements"])
    charged_x = (granted_blitz["priced_x"] if granted_blitz else
                 kicker_x if kicker_x is not None else response.get("x") or 0)
    if not variable_bestow or requirements.get("GENERIC", 0) >= units * charged_x:
        requirements["GENERIC"] -= units * charged_x
    price = {"requirements": requirements}
    if "snow" in option:
        price["snow"] = option["snow"]
    if granted_blitz is not None:
        price[GRANTED_BLITZ_FIELD] = granted_blitz
        from ...printed_mana_cost_model import PRINTED_PHYREXIAN_LIFE_FIELD
        if PRINTED_PHYREXIAN_LIFE_FIELD in option:
            price[PRINTED_PHYREXIAN_LIFE_FIELD] = option[PRINTED_PHYREXIAN_LIFE_FIELD]
    return price, units


def _maximum_affordable_x_with_mechanics(
    host: CastCostHost,
    seat: str,
    card: Any,
    program: Any,
    mechanics: Sequence[Mapping[str, Any]],
    *,
    spend_context: Any,
    minimum: int = 0,
    limit: int = 100,
    reserved_cards: Sequence[Any] = (),
    targeted_cost: Mapping[str, Any] | None = None,
    generic_credit: int = 0,
    reserved_credit_sources: Collection[str] = (),
    quoted_price: tuple[Mapping[str, Any], int] | None = None,
) -> int:
    from ...semantic_runtime.cast_costs import active_spell_mana_floor
    from .costs import _apply_payment_mechanics, _finish_mana_total
    from .source_placement import quote_cast_affordability
    from .static_modifiers import apply_cast_static_reductions

    mana_floor = active_spell_mana_floor(host)
    credit_sources = set(reserved_credit_sources)
    can_pay = quote_cast_affordability(host, seat, spend_context)
    batch_pay = getattr(can_pay, "batch_for_plain_costs", None)
    if (batch_pay is not None and quoted_price is not None
            and set(quoted_price[0]) == {"requirements"} and not mechanics
            and targeted_cost is None and not generic_credit and not reserved_cards and not credit_sources
            and minimum < limit):
        base, units = quoted_price

        def demands(start, end):
            prices = []
            for value in range(start, end):
                requirements = host._mana_vector(base["requirements"])
                requirements["GENERIC"] += units * value
                option = {"requirements": requirements}
                apply_cast_static_reductions(host, seat, card, option, program=program)
                payments = _finish_mana_total(host, seat, option, mechanics, mana_floor)
                payment = _apply_payment_mechanics(
                    host, seat, option, payments, {}, hint=True, spend_context=spend_context,
                )
                if payment is None or payment[1]:
                    return None
                prices.append(option["requirements"])
            return prices

        maximum = -1
        for start in range(minimum, limit + 1, 4):
            prices = demands(start, min(start + 4, limit + 1))
            if prices is None:
                break
            results = batch_pay(prices)
            if results is None:
                break
            for value, payable in enumerate(results, start):
                if not payable:
                    return maximum
                maximum = value
        else:
            return maximum
    maximum = -1
    for value in range(minimum, limit + generic_credit + 1):
        if quoted_price is None:
            printed, _ = host._compiled_printed_cost_options(
                seat, card, x_value=value, hint=False,
            )
        else:
            base, units = quoted_price
            requirements = dict(base["requirements"])
            requirements["GENERIC"] += units * value
            printed = ({**base, "requirements": requirements},)
        value_payable = False
        for raw_option in printed:
            option = copy.deepcopy(raw_option)
            option["requirements"] = host._mana_vector(option["requirements"])
            if targeted_cost is not None:
                option['targeted_cost'] = targeted_cost
                from .targeted_costs import apply_target_cost_increase
                apply_target_cost_increase(option)
            if generic_credit:
                option[HAND_CREDIT_AMOUNT] = generic_credit
            apply_cast_static_reductions(
                host,
                seat,
                card,
                option,
                program=program,
            )
            payments = _finish_mana_total(host, seat, option, mechanics, mana_floor)
            payment = _apply_payment_mechanics(
                host,
                seat,
                option,
                payments,
                {},
                hint=True,
                spend_context=spend_context,
                reserved_cards=reserved_cards,
            )
            if payment is None:
                continue
            _, selected = payment
            if can_pay(
                option["requirements"],
                exclude_sources={source.object_id for source in selected} | credit_sources,
                **cast_snow_payment_kwargs(option),
            ):
                value_payable = True
                break
        if not value_payable:
            break
        maximum = value
    return maximum
