"""Exact, fail-closed lowering helpers for turn-scoped replacement/reflection shields."""

from __future__ import annotations

from ..rules.combat_damage_reflection import (
    EYE_FOR_AN_EYE_CAPABILITY,
    MIRROR_STRIKE_CAPABILITY,
)
from ..rules.noncast_creature_entry_exile import (
    NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY,
    NONCAST_CREATURE_ENTRY_EXILE_DEPENDENCIES,
)
from ..rules.turn_controlled_graveyard_exile_return import (
    COSMIC_INTERVENTION_CAPABILITY,
    COSMIC_INTERVENTION_DEPENDENCIES,
)
from . import regex_working_set as re


_HALLOWED_MOONLIGHT_RE = re.compile(
    r"until end of turn, if a (?P<nontoken>nontoken )?creature would enter and it wasn['’]t cast, exile it instead\."
    r"(?P<draw> draw a card\.)?",
    re.I,
)
_MISTCALLER_RE = re.compile(
    r"sacrifice this creature: until end of turn, if a (?P<nontoken>nontoken )?creature would enter and it wasn['’]t cast, exile it instead\.",
    re.I,
)
_COSMIC_INTERVENTION_RE = re.compile(
    r"if a permanent you control would be put into a graveyard from the battlefield this turn, exile it instead\. "
    r"return it to the battlefield under its owner['’]s control at the beginning of the next end step\.",
    re.I,
)
_EYE_FOR_AN_EYE_RE = re.compile(
    r"the next time a source of your choice would deal damage to you this turn, instead that source deals that much damage "
    r"to you and .+ deals that much damage to that source['’]s controller\.",
    re.I,
)
_MIRROR_STRIKE_RE = re.compile(
    r"all combat damage that would be dealt to you this turn by target unblocked creature is dealt to its controller instead\.",
    re.I,
)


def _require_capabilities(registry, dependencies: tuple[str, ...]) -> None:
    missing = [cap for cap in dependencies if registry.capability(cap) is None]
    if missing:
        raise ValueError(f"Unsupported capability: {', '.join(missing)}")


def match_replacement_shield_lowering(
    text: str,
    *,
    capability_registry=None,
) -> dict[str, object] | None:
    """Match a verbatim turn-scoped replacement/reflection shield clause and fail closed if unregistered."""
    from ..rules.capabilities import load_default_capability_registry

    normalized = " ".join(text.split())
    if not normalized:
        return None
    registry = load_default_capability_registry() if capability_registry is None else capability_registry

    if (match := _HALLOWED_MOONLIGHT_RE.fullmatch(normalized)) is not None:
        _require_capabilities(registry, NONCAST_CREATURE_ENTRY_EXILE_DEPENDENCIES)
        return {
            "kind": "spell_noncast_creature_entry_exile",
            "schema_version": 1,
            "nontoken_only": bool(match["nontoken"]),
            "draw_cards": 1 if match["draw"] else 0,
            "capability_dependencies": NONCAST_CREATURE_ENTRY_EXILE_DEPENDENCIES,
        }

    if (match := _MISTCALLER_RE.fullmatch(normalized)) is not None:
        _require_capabilities(registry, NONCAST_CREATURE_ENTRY_EXILE_DEPENDENCIES)
        return {
            "kind": "activated_sacrifice_noncast_creature_entry_exile",
            "schema_version": 1,
            "nontoken_only": bool(match["nontoken"]),
            "cost": {"sacrifice_self": True},
            "capability_dependencies": NONCAST_CREATURE_ENTRY_EXILE_DEPENDENCIES,
        }

    if _COSMIC_INTERVENTION_RE.fullmatch(normalized) is not None:
        _require_capabilities(registry, COSMIC_INTERVENTION_DEPENDENCIES)
        return {
            "kind": "spell_turn_controlled_graveyard_exile_return",
            "schema_version": 1,
            "capability_dependencies": COSMIC_INTERVENTION_DEPENDENCIES,
        }

    if _EYE_FOR_AN_EYE_RE.fullmatch(normalized) is not None:
        deps = (EYE_FOR_AN_EYE_CAPABILITY, "damage.replacement.order")
        _require_capabilities(registry, deps)
        return {
            "kind": "spell_next_chosen_source_damage_reflect",
            "schema_version": 1,
            "capability_dependencies": deps,
        }

    if _MIRROR_STRIKE_RE.fullmatch(normalized) is not None:
        deps = (MIRROR_STRIKE_CAPABILITY, "damage.replacement.order")
        _require_capabilities(registry, deps)
        return {
            "kind": "spell_unblocked_attacker_damage_redirect",
            "schema_version": 1,
            "capability_dependencies": deps,
        }

    return None
