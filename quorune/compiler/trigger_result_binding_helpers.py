from __future__ import annotations

"""Shared binding predicates and text normalizers for trigger result templates."""


_COLORS = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}


def _norm(text: str) -> str:
    return " ".join(text.split())


def _norm_fold(text: str) -> str:
    return " ".join(text.split()).casefold()


def _norm_quote(text: str) -> str:
    return " ".join(text.replace("’", "'").split()).casefold()


def _is_binding(binding, body, event=None, variant=None, active_zone="battlefield") -> bool:
    return (
        body == binding.body
        and binding.active_zone == active_zone
        and (event is None or binding.event.value == event)
        and (variant is None or binding.variant == variant)
    )


def _is_upkeep(binding, body) -> bool:
    return _is_binding(binding, body, "step.begin", "your upkeep")


def _is_source_combat_player(binding, body) -> bool:
    return _is_binding(binding, body, "damage.dealt.self", "source_combat_damage_player")


def _is_source_attack(binding, body) -> bool:
    return _is_binding(binding, body, "creature.attacks", "source_attacks")


def _is_monarch_upkeep(binding, body, expected_condition) -> bool:
    from ..replacement.immutable import FrozenMap

    return _is_binding(binding, body, "step.begin") and FrozenMap(binding.event_condition or {}) == expected_condition
