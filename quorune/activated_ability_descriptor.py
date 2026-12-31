from __future__ import annotations

"""Closed serialized shape shared by activated-ability model boundaries.

This module deliberately validates only the canonical descriptor envelope.  The
rules-layer ``ActivatedAbility`` owns value semantics such as cost vocabulary,
activation limits, and executable outputs.  Domain models may depend on this
shape contract without importing that rules implementation.
"""

from dataclasses import dataclass
import re
from typing import Any, Mapping

from .cumulative_counter_upkeep import CounterPlacementCostSpec
from .util import ORDINARY_FIXED_MANA_PATTERN, mana_cost_to_vector


SOURCE_LIBRARY_BOTTOM_FIELD = "source_library_bottom"
FRACTIONAL_LIFE_PAYMENT_FIELD = "fractional_life_payment"
SOURCE_HAND_RETURN_FIELD = "source_hand_return"
SOURCE_HAND_RETURN_OFFER = "return_self_to_hand"
SOURCE_HAND_RETURN_CAPABILITY = "activation.source_zone_change.owner_hand"
TOP_LIBRARY_EXILE_FIELD = "exile_library_top"
SOURCE_LIBRARY_BOTTOM_OFFER = "bottom_library_self"
SOURCE_LIBRARY_BOTTOM_CAPABILITY = "activation.source_zone_change.owner_library_bottom"
SOURCE_LIBRARY_BOTTOM_TEXT = "put this creature on the bottom of its owner's library"

ABILITY_LOCAL_MANA_REDUCTION_FIELD = "ability_local_mana_reduction"
SOURCE_COUNTER_PLACEMENT_FIELD = "source_counter_placement_cost"
SOURCE_COUNTER_PLACEMENT_OFFER_FIELD = "place_source_counter"
SOURCE_COUNTER_PLACEMENT_COST = CounterPlacementCostSpec("-1/-1", "source")
SOURCE_MINUS_ZERO_MINUS_ONE_COST = CounterPlacementCostSpec("-0/-1", "source")
SOURCE_COUNTER_PLACEMENT_CAPABILITY = "activation.source_counter_placement.fixed"
SOURCE_MANA_COUNTER_PLACEMENT_CAPABILITY = "activation.mana.source_counter_placement"


def normalize_source_library_bottom_cost(text: str) -> str:
    return " ".join(text.casefold().replace("’", "'").split())


def source_library_bottom_mana_price(text: str) -> dict[str, int] | None:
    match = re.fullmatch(
        rf"(?P<mana>{ORDINARY_FIXED_MANA_PATTERN}), \{{T\}}, {SOURCE_LIBRARY_BOTTOM_TEXT}",
        normalize_source_library_bottom_cost(text), re.IGNORECASE,
    )
    if match is None:
        return None
    mana, _ = mana_cost_to_vector(match["mana"])
    return mana


def source_hand_return_mana_price(
    text: str, *, tap_source: bool, source_pattern: str = r"[^\n{}:;]+",
) -> dict[str, int] | None:
    """Match the exact tap requirement and any fixed mana before a source return."""
    mana_prefix = rf"(?P<mana>{ORDINARY_FIXED_MANA_PATTERN}), "
    prefix = mana_prefix + r"\{T\}, " if tap_source else rf"(?:{mana_prefix})?"
    match = re.fullmatch(
        rf"{prefix}return (?:{source_pattern}) to its owner's hand",
        " ".join(text.replace("’", "'").split()), re.IGNORECASE,
    )
    if match is None:
        return None
    mana, _ = mana_cost_to_vector(match["mana"] or "")
    return mana if match["mana"] is None or any(mana.values()) else None


@dataclass(frozen=True, slots=True)
class PageCounterPrice:
    counter_name = "page"
    recipient_scope = "source"
    schema_version = 2

    def to_dict(self):
        return {"counter_name": self.counter_name, "recipient_scope": self.recipient_scope,
                "schema_version": self.schema_version}


PAGE_PRICE = PageCounterPrice()
def is_page_descriptor(value):
    return (isinstance(value, Mapping) and type(value.get("schema_version")) is int
            and dict(value) == PAGE_PRICE.to_dict())


def decode_source_counter_placement_cost(value: Any) -> CounterPlacementCostSpec | PageCounterPrice:
    if is_page_descriptor(value):
        return PAGE_PRICE
    cost = CounterPlacementCostSpec.from_dict(value)
    if cost not in (SOURCE_COUNTER_PLACEMENT_COST, SOURCE_MINUS_ZERO_MINUS_ONE_COST):
        raise ValueError("The fixed source counter price requires one -1/-1 or -0/-1 counter on the source")
    return cost

ACTIVATED_ABILITY_DESCRIPTOR_FIELDS = frozenset(
    {
        "schema_version",
        "ability_id",
        "line_index",
        "oracle_line",
        "cost_text",
        "effect_text",
        "zones",
        "mana",
        "complex_symbols",
        "tap_source",
        "untap_source",
        "discard_source",
        "sacrifice_source",
        "exile_source",
        "life_payment",
        "energy_payment",
        "loyalty_delta",
        "choices",
        "uncompiled_costs",
        "mana_ability",
        "sorcery_speed",
        "generic_reduction_per_legendary_creature",
        "builtin_semantic_key",
        "target_schema",
        "crew_threshold",
        "fixed_mana_outputs",
        "color_set_mana_output",
        "activation_limit",
        "library_search_types",
        "activation_conditions",
        "dynamic_mana_output",
        "mana_spend_restriction",
    }
)
_OPTIONAL_DESCRIPTOR_FIELDS = frozenset({"exert_source", "discard_hand", "linked_exile_mana_value", "ticket_payment", FRACTIONAL_LIFE_PAYMENT_FIELD}) | frozenset(
    {ABILITY_LOCAL_MANA_REDUCTION_FIELD, "announced_energy_reanimation", "activation_grantor", SOURCE_LIBRARY_BOTTOM_FIELD, SOURCE_HAND_RETURN_FIELD, "variable_colored_reveal_price", "announced_x_symbols", "announced_x_minimum", "loyalty_x", "boast", "forecast", "fixed_mana_result", "granting_attachment_payment", "mana_cost_options", "mill_library_cost", TOP_LIBRARY_EXILE_FIELD, "power_up", "random_discard_payment", "reconfigure", "saddle_threshold", SOURCE_COUNTER_PLACEMENT_FIELD, "source_counter_removal_cost", "waterbend"}
)

_SEQUENCE_FIELDS = (
    "zones",
    "complex_symbols",
    "choices",
    "uncompiled_costs",
    "fixed_mana_outputs",
    "library_search_types",
    "activation_conditions",
)
_TYPED_ENTRY_FIELDS = (
    "choices",
    "fixed_mana_outputs",
    "activation_conditions",
)


def validate_activated_ability_descriptor(value: Any) -> Mapping[str, Any]:
    """Validate and return one strict schema-v1 descriptor mapping.

    Callers must provide its canonical JSON-compatible representation.  Frozen
    values should be thawed before this boundary so tuple/list differences do
    not make domain validation depend on a particular immutable container.
    """

    if (
        not isinstance(value, Mapping)
        or not ACTIVATED_ABILITY_DESCRIPTOR_FIELDS.issubset(value)
        or not set(value).issubset(
            ACTIVATED_ABILITY_DESCRIPTOR_FIELDS | _OPTIONAL_DESCRIPTOR_FIELDS
        )
    ):
        raise ValueError("activated abilities use a closed schema")
    if "linked_exile_mana_value" in value and value["linked_exile_mana_value"] is not True:
        raise ValueError("A linked-exile mana price must be marked true")
    if "ticket_payment" in value and (
        type(value["ticket_payment"]) is not int or value["ticket_payment"] <= 0
    ):
        raise ValueError("Numbered ticket costs require a positive integer")
    if type(value["schema_version"]) is not int or value["schema_version"] != 1:
        raise ValueError("unsupported activated ability schema version")
    if "announced_energy_reanimation" in value and value["announced_energy_reanimation"] is not True:
        raise ValueError("The optional announced energy reanimation marker must be true")
    if "activation_grantor" in value and (
        type(value["activation_grantor"]) is not str or not value["activation_grantor"].strip()
        or value["activation_grantor"].startswith("$")
    ):
        raise ValueError("An activation grantor requires one bound player")
    if any(field in value and value[field] is not True
           for field in (SOURCE_LIBRARY_BOTTOM_FIELD, SOURCE_HAND_RETURN_FIELD)):
        raise ValueError("Optional fixed source destination markers must be true")
    if 'loyalty_x' in value and value['loyalty_x'] is not True:
        raise ValueError('Optional variable loyalty marker must be true')
    if 'reconfigure' in value and value['reconfigure'] is not True:
        raise ValueError('Optional Reconfigure marker must be true')
    if "announced_x_minimum" in value and (type(value["announced_x_minimum"]) is not int
            or value["announced_x_minimum"] != 1):
        raise ValueError("Announced activation X minimum must be one")
    if 'announced_x_symbols' in value and (type(value['announced_x_symbols']) is not int or value['announced_x_symbols'] <= 0):
        raise ValueError('Announced X symbol count must be a positive integer')
    if 'boast' in value and value['boast'] is not True:raise ValueError('Optional Boast marker must be true')
    if 'forecast' in value and value['forecast'] is not True:raise ValueError('Optional Forecast marker must be true')
    if "saddle_threshold" in value and (type(value["saddle_threshold"]) is not int or value["saddle_threshold"] < 0):
        raise ValueError("Optional Saddle threshold must be a nonnegative integer")
    if 'random_discard_payment' in value and (type(value['random_discard_payment']) is not int or not 1<=value['random_discard_payment']<=4):
        raise ValueError('Optional random-discard cost must be an exact positive supported count')
    if TOP_LIBRARY_EXILE_FIELD in value and value[TOP_LIBRARY_EXILE_FIELD] is not True:
        raise ValueError("The optional library-top exile price must be true")
    if "exert_source" in value and value["exert_source"] is not True:
        raise ValueError("The optional exert price must be true")
    if "discard_hand" in value and value["discard_hand"] is not True:
        raise ValueError("The optional whole-hand price must be true")
    if "mill_library_cost" in value and (type(value["mill_library_cost"]) is not int or value["mill_library_cost"] != 1):
        raise ValueError("The optional library Mill cost must be exactly one")
    if any(not isinstance(value[field], list) for field in _SEQUENCE_FIELDS):
        raise ValueError("activated ability sequence fields must be arrays")
    if not isinstance(value["mana"], Mapping):
        raise ValueError("activated ability mana must be an object")
    if value["target_schema"] is not None and not isinstance(
        value["target_schema"], Mapping
    ):
        raise ValueError("activated ability target_schema must be an object or null")
    if value["color_set_mana_output"] is not None and not isinstance(
        value["color_set_mana_output"], Mapping
    ):
        raise ValueError(
            "activated ability color_set_mana_output must be an object or null"
        )
    if any(
        not isinstance(entry, Mapping)
        for field in _TYPED_ENTRY_FIELDS
        for entry in value[field]
    ):
        raise ValueError("activated ability typed entries must be objects")
    if "mana_cost_options" in value and (
        not isinstance(value["mana_cost_options"], list)
        or any(
            not isinstance(entry, Mapping)
            for entry in value["mana_cost_options"]
        )
    ):
        raise ValueError("activation mana-cost options must be objects")
    if "source_counter_removal_cost" in value and not isinstance(
        value["source_counter_removal_cost"], Mapping
    ):
        raise ValueError(
            "source_counter_removal_cost must be an object when present"
        )
    if SOURCE_COUNTER_PLACEMENT_FIELD in value:
        decode_source_counter_placement_cost(value[SOURCE_COUNTER_PLACEMENT_FIELD])
    if FRACTIONAL_LIFE_PAYMENT_FIELD in value:
        from .fractional_life_payment_model import FractionalLifePaymentSpec
        FractionalLifePaymentSpec.from_dict(value[FRACTIONAL_LIFE_PAYMENT_FIELD])
    if "power_up" in value:
        from .power_up_model import PowerUpSpec
        PowerUpSpec.from_dict(value["power_up"])
    if 'fixed_mana_result' in value:
        from .fixed_mana_results import FixedManaResultSpec
        FixedManaResultSpec.from_dict(value['fixed_mana_result'])
    if 'granting_attachment_payment' in value:
        from .granted_activation_model import GrantingAttachmentPayment, GrantingAttachmentPaymentKind
        payment = GrantingAttachmentPayment.from_dict(value['granting_attachment_payment'])
        if payment.kind is not GrantingAttachmentPaymentKind.UNATTACH_SOURCE and payment.granting_object is None:
            raise ValueError('Granted activation must name the Equipment incarnation')
    return value
