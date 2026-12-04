"""Dispatch an operation through its live, typed family handler table."""

from ..errors import GameRuleError


def apply_owned_effect(handlers, host, effect, *, actor, operation, reason):
    handler = handlers.get(operation)
    if handler is None:
        raise GameRuleError(f"Unsupported owned effect {operation!r}")
    return handler(host, effect, actor=actor, operation=operation, reason=reason)
