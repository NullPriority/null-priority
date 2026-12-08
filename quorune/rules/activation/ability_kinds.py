"""Ordinary ability selector boundary for the native cost compiler."""

from ...native_rules import native


def activation_matches_cost_scope(host, source, ability, scope):
    return native.ActivationPriceCompiler.activation_matches_cost_scope(host, source, ability, scope)
