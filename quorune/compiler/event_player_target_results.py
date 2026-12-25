"""Native source-spanned event-player target compiler."""

from ..native_rules import native
EventPlayerTargets = native.EventPlayerTargets


def event_player_target_result(binding, body, *, compile_result, card_name=None):
    return EventPlayerTargets.compiler(binding, body, compile_result, card_name)
