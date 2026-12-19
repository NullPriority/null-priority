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


def compile_replacement_shield_effect(
    text: str,
    *,
    capability_registry=None,
) -> dict[str, object] | None:
    """Compile a verbatim shield clause into the closed move_if_in_zone dispatch effect."""
    from ..effect_runtime.replacement_shields import REPLACEMENT_SHIELD_OP_FIELD

    lowered = match_replacement_shield_lowering(text, capability_registry=capability_registry)
    if lowered is None:
        return None
    kind_map = {
        "spell_noncast_creature_entry_exile": "noncast_creature_entry_exile",
        "activated_sacrifice_noncast_creature_entry_exile": "noncast_creature_entry_exile",
        "spell_turn_controlled_graveyard_exile_return": "turn_controlled_graveyard_exile_return",
        "spell_next_chosen_source_damage_reflect": "next_chosen_source_damage_reflect",
        "spell_unblocked_attacker_damage_redirect": "unblocked_attacker_damage_redirect",
    }
    payload: dict[str, object] = {"kind": kind_map[lowered["kind"]], "schema_version": 1}
    if "nontoken_only" in lowered:
        payload["nontoken_only"] = lowered["nontoken_only"]
    if "draw_cards" in lowered:
        payload["draw_cards"] = lowered["draw_cards"]
    effect: dict[str, object] = {"op": "move_if_in_zone", REPLACEMENT_SHIELD_OP_FIELD: payload}
    if lowered["kind"] == "spell_unblocked_attacker_damage_redirect":
        effect["target"] = "$target.0"
    return effect


def cosmic_intervention_spell_node(
    *,
    node_id,
    line,
    material_line,
    span,
    type_line,
    capability_registry,
    capability_profile,
):
    """Lower Cosmic Intervention's instant/sorcery replacement-and-delayed-return clause."""
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..characteristic_evaluation import type_parts
    from ..effect_runtime.replacement_shields import REPLACEMENT_SHIELD_OP_FIELD
    from .ir_model import OracleNode

    normalized = " ".join(material_line.split())
    if _COSMIC_INTERVENTION_RE.fullmatch(normalized) is None or capability_registry is None:
        return None
    card_types = set(type_parts(str(type_line or ""))[0])
    if not card_types.intersection({"instant", "sorcery"}):
        return None
    closure = capability_registry.closure(COSMIC_INTERVENTION_DEPENDENCIES, profile=capability_profile)
    if not closure.trusted or closure.blockers:
        return None
    effect = {
        "op": "move_if_in_zone",
        REPLACEMENT_SHIELD_OP_FIELD: {
            "kind": "turn_controlled_graveyard_exile_return",
            "schema_version": 1,
        },
    }
    return OracleNode(
        node_id=node_id,
        kind="spell_ability",
        text=line,
        span=span,
        active_zone="stack",
        event="resolve",
        effects=(effect,),
        lowerable=True,
        exact=True,
        template_id="spell-turn-controlled-graveyard-exile-return-v1",
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=(
            "cr-603-handling-triggered-abilities",
            "cr-614-replacement-effects",
            "replacement-shield",
        ),
        capability_dependencies=COSMIC_INTERVENTION_DEPENDENCIES,
        capability_closure=closure.reachable,
        capability_profile=closure.profile,
        capability_fingerprint=closure.fingerprint,
    )


def eye_for_an_eye_spell_node(
    *,
    node_id,
    line,
    material_line,
    span,
    type_line,
    capability_registry,
    capability_profile,
):
    """Lower Eye for an Eye's instant/sorcery resolution-time source choice + reflection shield."""
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..characteristic_evaluation import type_parts
    from ..rules.combat_damage_reflection import (
        EYE_FOR_AN_EYE_DEPENDENCIES,
        EYE_FOR_AN_EYE_TEMPLATE,
        eye_for_an_eye_choice_effect,
    )
    from .ir_model import OracleNode

    normalized = " ".join(material_line.split())
    if _EYE_FOR_AN_EYE_RE.fullmatch(normalized) is None or capability_registry is None:
        return None
    card_types = set(type_parts(str(type_line or ""))[0])
    if not card_types.intersection({"instant", "sorcery"}):
        return None
    closure = capability_registry.closure(EYE_FOR_AN_EYE_DEPENDENCIES, profile=capability_profile)
    if not closure.trusted or closure.blockers:
        return None
    return OracleNode(
        node_id=node_id,
        kind="spell_ability",
        text=line,
        span=span,
        active_zone="stack",
        event="resolve",
        effects=(eye_for_an_eye_choice_effect(),),
        lowerable=True,
        exact=True,
        template_id=EYE_FOR_AN_EYE_TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=(
            "cr-120-damage",
            "cr-614-replacement-effects",
            "damage-reflection-shield",
        ),
        capability_dependencies=EYE_FOR_AN_EYE_DEPENDENCIES,
        capability_closure=closure.reachable,
        capability_profile=closure.profile,
        capability_fingerprint=closure.fingerprint,
    )


def mirror_strike_spell_node(
    *,
    node_id,
    line,
    material_line,
    span,
    type_line,
    capability_registry,
    capability_profile,
):
    """Lower Mirror Strike's instant/sorcery targeted unblocked-attacker redirection shield."""
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..characteristic_evaluation import type_parts
    from ..rules.combat_damage_reflection import (
        MIRROR_STRIKE_DEPENDENCIES,
        MIRROR_STRIKE_TEMPLATE,
        mirror_strike_effect,
        mirror_strike_target_schema,
    )
    from .ir_model import OracleNode

    normalized = " ".join(material_line.split())
    if _MIRROR_STRIKE_RE.fullmatch(normalized) is None or capability_registry is None:
        return None
    card_types = set(type_parts(str(type_line or ""))[0])
    if not card_types.intersection({"instant", "sorcery"}):
        return None
    closure = capability_registry.closure(MIRROR_STRIKE_DEPENDENCIES, profile=capability_profile)
    if not closure.trusted or closure.blockers:
        return None
    return OracleNode(
        node_id=node_id,
        kind="spell_ability",
        text=line,
        span=span,
        active_zone="stack",
        event="resolve",
        target_schema=mirror_strike_target_schema(),
        effects=(mirror_strike_effect(),),
        lowerable=True,
        exact=True,
        template_id=MIRROR_STRIKE_TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=(
            "cr-120-damage",
            "cr-614-replacement-effects",
            "combat-damage-redirection",
        ),
        capability_dependencies=MIRROR_STRIKE_DEPENDENCIES,
        capability_closure=closure.reachable,
        capability_profile=closure.profile,
        capability_fingerprint=closure.fingerprint,
    )
