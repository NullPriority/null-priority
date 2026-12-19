from __future__ import annotations

"""Rottenmouth Viper: optional nonland-sacrifice cost reduction and blight punisher trigger."""

from collections.abc import Mapping
from dataclasses import dataclass
import re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from .casting_additional_costs import (
    FixedZoneChangeAdditionalCost,
    NONLAND_SACRIFICE_PRICE_VERSION,
    fixed_zone_change_cost_candidates,
)
from .casting.optional_creature_payments import SACRIFICE_CREDIT_AMOUNT


NONLAND_SACRIFICE_CREDIT_COST = "optional_nonland_sacrifice_credit"
NONLAND_SACRIFICE_CREDIT_CAPABILITY = "casting.additional_cost.optional_nonland_sacrifice_credit"
NONLAND_SACRIFICE_CREDIT_TEMPLATE = "optional-nonland-sacrifice-credit-v1"
_NONLAND_GENERIC_CREDIT = 1
_NONLAND_PRICE_TEXT = (
    "as an additional cost to cast this spell, you may sacrifice any number of nonland permanents. "
    "this spell costs {1} less to cast for each permanent sacrificed this way."
)

BLIGHT_PUNISHER_CAPABILITY = "trigger.result.blight_counter_opponent_punisher"
BLIGHT_PUNISHER_OP = "repeat_blight_punisher_choice"
BLIGHT_PUNISHER_STEP_OP = "blight_punisher_opponent_choice"
BLIGHT_PUNISHER_TEMPLATE = "rottenmouth-viper-blight-punisher-v1"
BLIGHT_PUNISHER_TEXT = (
    "put a blight counter on it. then for each blight counter on it, each opponent loses 4 life "
    "unless that player sacrifices a nonland permanent of their choice or discards a card."
)
BLIGHT_PUNISHER_DEPENDENCIES = (
    BLIGHT_PUNISHER_CAPABILITY,
    "counter.producer.fixed_effect",
    "life.change.effect",
    "choice.affected_player.fixed_sacrifice",
    "choice.affected_player.fixed_discard",
    "zone.change.destination_replacement",
)


def nonland_sacrifice_predicate() -> ObjectQuerySpec:
    return ObjectQuerySpec(
        zones=("battlefield",),
        controller="$actor",
        excluded_types=("land",),
        known_to_actor=True,
    )


def nonland_sacrifice_credit_cost_schema() -> dict:
    return {
        NONLAND_SACRIFICE_CREDIT_COST: {
            "schema_version": 1,
            "generic_per_permanent": _NONLAND_GENERIC_CREDIT,
        }
    }


def nonland_sacrifice_credit_dependencies(cost_schema: object) -> tuple[str, ...]:
    if not isinstance(cost_schema, Mapping) or NONLAND_SACRIFICE_CREDIT_COST not in cost_schema:
        return ()
    price = cost_schema[NONLAND_SACRIFICE_CREDIT_COST]
    if (
        set(cost_schema) != {NONLAND_SACRIFICE_CREDIT_COST}
        or not isinstance(price, Mapping)
        or set(price) != {"schema_version", "generic_per_permanent"}
        or type(price["schema_version"]) is not int
        or price["schema_version"] != 1
        or type(price["generic_per_permanent"]) is not int
        or price["generic_per_permanent"] != _NONLAND_GENERIC_CREDIT
    ):
        raise ValueError("Optional nonland sacrifice credit requires its exact {1}-per-permanent price")
    return (NONLAND_SACRIFICE_CREDIT_CAPABILITY, "casting.additional_cost.fixed_sacrifice")


def nonland_permanent_payment(count: int) -> FixedZoneChangeAdditionalCost:
    return FixedZoneChangeAdditionalCost(
        operation="sacrifice_one",
        choice_field="sacrifice_cards",
        predicate=nonland_sacrifice_predicate(),
        schema_version=NONLAND_SACRIFICE_PRICE_VERSION,
        count=count,
    )


def expand_nonland_sacrifice_credit_options(host, seat, source, options, cost_schema):
    if not nonland_sacrifice_credit_dependencies(cost_schema):
        return options
    candidates = fixed_zone_change_cost_candidates(
        host,
        actor=seat,
        cost=nonland_permanent_payment(1),
        exclude_object_id=source.object_id,
    )
    paid = []
    for option in options:
        for count in range(1, len(candidates) + 1):
            price = nonland_permanent_payment(count).to_descriptor()
            count_option = {
                **option,
                "id": f"{option['id']}+nonland-sacrifice-credit:{count}",
                "label": (
                    f"{option.get('label') or 'Cast'} and sacrifice {count} "
                    f"nonland permanent{'s' if count != 1 else ''}"
                ),
                "_additional_option_costs": [*option.get("_additional_option_costs", ()), price],
                SACRIFICE_CREDIT_AMOUNT: _NONLAND_GENERIC_CREDIT * count,
            }
            paid.append(count_option)
    return [*options, *paid]


@dataclass(frozen=True, slots=True)
class NonlandSacrificeCreditTemplate:
    template_id: str = NONLAND_SACRIFICE_CREDIT_TEMPLATE

    @property
    def cost_schema(self) -> dict:
        return nonland_sacrifice_credit_cost_schema()


def nonland_sacrifice_credit_template(text: str) -> NonlandSacrificeCreditTemplate | None:
    if " ".join(text.replace("\u2019", "'").split()).casefold() == _NONLAND_PRICE_TEXT:
        return NonlandSacrificeCreditTemplate()
    return None


def blight_punisher_effects() -> tuple[dict, dict]:
    return (
        {
            "op": "place_counters",
            "card": "$source.zone_object",
            "counter": "blight",
            "amount": 1,
            "source": "$source",
        },
        {"op": BLIGHT_PUNISHER_OP, "schema_version": 1},
    )


def blight_punisher_template(body: str) -> tuple[str, tuple[dict, ...], None, tuple[str, ...]] | None:
    normalized = " ".join(body.replace("\u2019", "'").casefold().split())
    if normalized != BLIGHT_PUNISHER_TEXT:
        return None
    return (BLIGHT_PUNISHER_TEMPLATE, blight_punisher_effects(), None, ())


def uses_blight_punisher(effect: object) -> bool:
    return isinstance(effect, Mapping) and effect.get("op") in {
        BLIGHT_PUNISHER_OP,
        BLIGHT_PUNISHER_STEP_OP,
    }


def blight_punisher_runtime_dependencies(program) -> tuple[str, ...]:
    if not any(uses_blight_punisher(effect) for effect in program.effects):
        return ()
    if (
        program.event != "permanent.event"
        and program.event not in {"permanent.enter", "creature.attacks"}
        or program.active_zone != "battlefield"
        or not program.ability_id.startswith("trigger:")
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or program.trigger_limit is not None
        or len(program.effects) != 2
        or FrozenMap(program.effects[0]) != FrozenMap(blight_punisher_effects()[0])
        or FrozenMap(program.effects[1]) != FrozenMap(blight_punisher_effects()[1])
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
    ):
        raise ValueError("Blight punisher requires its exact enters-or-attacks trigger and effects")
    return BLIGHT_PUNISHER_DEPENDENCIES


def is_closed_blight_punisher_program(program) -> bool:
    if not any(uses_blight_punisher(effect) for effect in program.effects):
        return False
    try:
        required = blight_punisher_runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


__all__ = [
    "BLIGHT_PUNISHER_CAPABILITY",
    "BLIGHT_PUNISHER_DEPENDENCIES",
    "BLIGHT_PUNISHER_OP",
    "BLIGHT_PUNISHER_STEP_OP",
    "BLIGHT_PUNISHER_TEMPLATE",
    "NONLAND_SACRIFICE_CREDIT_CAPABILITY",
    "NONLAND_SACRIFICE_CREDIT_COST",
    "NONLAND_SACRIFICE_CREDIT_TEMPLATE",
    "NONLAND_SACRIFICE_PRICE_VERSION",
    "blight_punisher_effects",
    "blight_punisher_runtime_dependencies",
    "blight_punisher_template",
    "expand_nonland_sacrifice_credit_options",
    "is_closed_blight_punisher_program",
    "nonland_permanent_payment",
    "nonland_sacrifice_credit_cost_schema",
    "nonland_sacrifice_credit_dependencies",
    "nonland_sacrifice_credit_template",
    "nonland_sacrifice_predicate",
    "uses_blight_punisher",
]
