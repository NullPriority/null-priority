"""Lower the exact untargeted sorcery activation that adds a combat and main."""

from .dependency_gate import DependencyGate, explicit_capabilities_gate
from ..extra_combat_model import (
    ATTACKING_KEYWORDS_COMBAT_MECHANIC, CONTROLLED_UNTAP_COMBAT_MECHANIC, ExtraCombatUntap,
    extra_combat_effect, extra_combat_node_capabilities,
)
from ..rules.controlled_creature_main_combat import (
    controlled_main_combat_node_capabilities, keywords_combat_activation_is_closed, ordinary_sorcery_combat_activation,
)


_BODY = (
    "untap all creatures you control. after this main phase, there is an additional "
    "combat phase followed by an additional main phase."
)


_ATTACKING_KEYWORDS_BODY = (
    "untap all attacking creatures. they gain trample, lifelink, and haste until end of turn. "
    "after this phase, there is an additional combat phase."
)


def controlled_untap_combat_activation(ability, text, *, public_timing):
    material = " ".join(text.casefold().split())
    if public_timing is None and material.removesuffix(" activate only during combat.") == _ATTACKING_KEYWORDS_BODY:
        if not keywords_combat_activation_is_closed(ability):
            return None
        effect = extra_combat_effect(ExtraCombatUntap.ATTACKING_CREATURES_WITH_KEYWORDS)
        return f"{ATTACKING_KEYWORDS_COMBAT_MECHANIC}-v1", (effect,), None, (ATTACKING_KEYWORDS_COMBAT_MECHANIC,)
    material = material.removesuffix(" activate only as a sorcery.")
    if public_timing is not None or material != _BODY or not ordinary_sorcery_combat_activation(ability):
        return None
    effect = extra_combat_effect(ExtraCombatUntap.CONTROLLED_CREATURES_MAIN_PAIR)
    return f"{CONTROLLED_UNTAP_COMBAT_MECHANIC}-v1", (effect,), None, (CONTROLLED_UNTAP_COMBAT_MECHANIC,)


def controlled_untap_combat_activation_gate(**scope):
    if ATTACKING_KEYWORDS_COMBAT_MECHANIC in scope["mechanics"]:
        required = extra_combat_node_capabilities(
            effects=scope["effects"], target_schema=scope["target_schema"], mechanic_ids=scope["mechanics"],
        )
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        ) if scope["active_zone"] == "battlefield" and required else DependencyGate(
            blockers=(f"mechanic:{ATTACKING_KEYWORDS_COMBAT_MECHANIC}",),
        )
    if CONTROLLED_UNTAP_COMBAT_MECHANIC not in scope["mechanics"]:
        return None
    required = controlled_main_combat_node_capabilities(scope["effects"], scope["target_schema"], scope["cost_schema"])
    if scope["active_zone"] != "battlefield" or not required:
        return DependencyGate(blockers=(f"mechanic:{CONTROLLED_UNTAP_COMBAT_MECHANIC}",))
    return explicit_capabilities_gate(
        required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
    )
