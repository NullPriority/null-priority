"""Stable compiler entry points for native damage event binding."""

from ..native_rules import native


_bindings = native.DamageEventBindings


def recipient_damage_source_counter_kind(body: str) -> str | None:
    return _bindings.recipient_damage_source_counter_kind(body)


def damage_permanent_binding_spec(text, *, card_name):
    return _bindings.damage_permanent_binding_spec(text, card_name)
