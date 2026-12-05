"""Stable Python entry points for native per-player target compilation."""

from ..native_rules import native


PER_PLAYER_TARGET_CAPABILITY = "target.set.one_per_player"
PER_PLAYER_TARGET_MECHANIC = "fixed-per-player-target-set"

_compiler = native.PerPlayerTargetCompiler


def paired_controller_return_template(text):
    return _compiler.paired_controller_return_template(text)


def per_player_target_set_template(text):
    return _compiler.per_player_target_set_template(text)


def controlled_destruction_source_counter_template(text):
    return _compiler.controlled_destruction_source_counter_template(text)
