"""Closed destruction followed by a source power bonus from the original target."""

from ..replacement.immutable import thaw_value
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY
from .target_destruction_mana_value_tokens import TARGET_DESTRUCTION_MANA_TOKEN_AMOUNT
from .activation.paid_characteristic_price import paid_enchantment_pump_effect


def removal_power_dependencies(effects, schema, cost):
    if len(effects) != 2 or not cost or cost.get("text") != "{3}{R}":
        return ()
    if thaw_value(cost.get("mana")) != {**dict.fromkeys("WUBRGC", 0), "GENERIC": 3, "R": 1}:
        return ()
    if any(value for key, value in cost.items() if key not in {"text", "mana"}):
        return ()
    expected = [{"op": "destroy", "card": "$target.0"},
                {**paid_enchantment_pump_effect(), "power": TARGET_DESTRUCTION_MANA_TOKEN_AMOUNT.to_dict()}]
    if (thaw_value(effects) != expected or thaw_value(schema) != {
            "count": 1, "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["artifact"]}):
        return ()
    return (SCALAR_AMOUNT_CAPABILITY, "quantity_expression.declared_effect_amount",
            "target.revalidate_resolution", "permanent.destroy.effect",
            "continuous.resolution.fixed_source_characteristics_until_end_of_turn")
