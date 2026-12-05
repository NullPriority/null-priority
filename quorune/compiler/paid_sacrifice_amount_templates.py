"""Python compiler callback boundary for the paid-sacrifice native owner."""

from ..native_rules import native


_compiler = native.PaidSacrificeAmountCompiler


def has_paid_creature_mana_value_output(text: str) -> bool:
    return _compiler.has_paid_creature_mana_value_output(text)


def paid_sacrifice_activation_mana_output(ability):
    return _compiler.paid_sacrifice_activation_mana_output(ability)


def _paid_sacrifice_stat_template(source, *, source_name, compile_fixed):
    return _compiler.paid_sacrifice_stat_template(source, source_name, compile_fixed)


def paid_sacrifice_amount_template(text, *, cost_schema, source_name, compile_fixed):
    return _compiler.paid_sacrifice_amount_template(text, cost_schema, source_name, compile_fixed)
