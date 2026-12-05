from __future__ import annotations

"""Python compiler signatures for native prevention and outcome templates."""

from ..native_rules import native


_compiler = native.OutcomeTemplates


def static_damage_unpreventability_handler(text):
    return _compiler.static_damage_unpreventability_handler(text)


def turn_damage_prevention_template(text, *, card_name, source_is_permanent):
    return _compiler.turn_damage_prevention_template(text, card_name, source_is_permanent)


def turn_received_damage_watch_template(text, *, source_is_permanent):
    return _compiler.turn_received_damage_watch_template(text, source_is_permanent)
