"""Native source-spanned event-player target compiler."""

from _quorune_rules_native import EventPlayerTargets


def event_player_target_result(binding, body, *, compile_result, card_name=None):
    return EventPlayerTargets.compiler(binding, body, compile_result, card_name)
