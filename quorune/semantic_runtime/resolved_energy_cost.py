"""Lower an accepted energy choice using current authoritative quantities."""

from _quorune_rules_native import FixedPaymentShapes

from .energy_payment import PayEnergyIntent


def positive_energy_choice(actor, available, selected, reason):
    if not FixedPaymentShapes.resolved_energy_cost(available, selected, None):
        raise ValueError("Expected a payable positive energy amount")
    return PayEnergyIntent(actor, actor, selected, reason)


def energy_alternative_cost(actor, available, mana_value, reason):
    if mana_value is None or not FixedPaymentShapes.resolved_energy_cost(
        available, mana_value, mana_value
    ):
        raise ValueError("Cannot pay the spell's mana value in energy")
    # Empty payment still means the cast was accepted, never a decline.
    return () if mana_value == 0 else (PayEnergyIntent(actor, actor, mana_value, reason),)
