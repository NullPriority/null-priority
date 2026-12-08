"""Python signatures for the native static cost compiler."""

from ..native_rules import native


_compiler = native.ActivationPriceCompiler


def _modifier_subject(head):
    return _compiler.modifier_subject(head)


def static_activation_cost_modifier_handler(text):
    return _compiler.static_activation_cost_modifier_handler(text)


def activation_cost_modifier_handler(text, *, source_name):
    return _compiler.activation_cost_modifier_handler(text, source_name)
