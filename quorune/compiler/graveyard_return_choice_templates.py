"""Python host boundary for the native graveyard return compiler."""

from ..native_rules import native


_compiler = native.GraveyardReturnChoiceCompiler


def combat_surveil_land_return_template(binding, body):
    return _compiler.combat_surveil_land_return_template(binding, body)


def graveyard_return_choice_template(text):
    return _compiler.graveyard_return_choice_template(text)


def defending_nonland_return_template(binding, body):
    return _compiler.defending_nonland_return_template(binding, body)
