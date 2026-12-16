"""The tap-only ingress into the common committed Mill play grant."""

from _quorune_rules_native import ScopedCommittedMill, native_tap_mill_turn_play_body

from ..rules.owner_library_position_shapes import has_exact_tap_price
from ..rules.scoped_committed_mill import (
    COMMITTED_MILL_PLAY_CAPABILITY, COMMITTED_MILL_PLAY_KIND, SCOPED_COMMITTED_MILL_MECHANIC, scoped_committed_mill_effect,
)
from .activated_costs import activated_ability_cost
from .dependency_gate import DependencyGate, explicit_capabilities_gate

TAP_MILL_PLAY_MECHANIC = "tap-only-committed-mill-play"
TAP_PRICE_CAPABILITY = "activation.tap_untap_cost.haste"
CREATURE = "required_owned_creature_after_mill"
CREATURE_CAP = "zone.mill.required_creature_from_current_owned_graveyard"


def tap_mill_play_template(ability, text, *, public_timing):
    if (public_timing is not None or ability.zones != ("battlefield",) or ability.mana_ability
            or ability.sorcery_speed or ability.target_schema is not None or ability.activation_conditions
            ):
        return None
    if ScopedCommittedMill.creature_body(" ".join(text.split())) and ScopedCommittedMill.creature_price(
            activated_ability_cost(ability, public_timing=public_timing)):
        return ("activated-mill-required-tapped-creature-v1", (scoped_committed_mill_effect(CREATURE, 4),),
                None, ("mill", SCOPED_COMMITTED_MILL_MECHANIC, CREATURE))
    if (not native_tap_mill_turn_play_body(" ".join(text.split()))
            or not has_exact_tap_price(activated_ability_cost(ability, public_timing=public_timing))):
        return None
    return ("tap-mill-committed-public-play-v1", (scoped_committed_mill_effect(COMMITTED_MILL_PLAY_KIND, 1),),
            None, ("mill", SCOPED_COMMITTED_MILL_MECHANIC, TAP_MILL_PLAY_MECHANIC))


def tap_mill_play_activation_gate(**scope):
    if not {CREATURE, TAP_MILL_PLAY_MECHANIC}.intersection(scope["mechanics"]):
        return None
    from ..rules.scoped_committed_mill import scoped_committed_mill_node_capabilities

    required = scoped_committed_mill_node_capabilities(scope["effects"], scope["target_schema"], scope["mechanics"])
    if CREATURE in scope["mechanics"]:
        if (CREATURE_CAP not in required or scope["active_zone"] != "battlefield"
                or not ScopedCommittedMill.creature_price(scope["cost_schema"])):
            return DependencyGate(blockers=(f"mechanic:{CREATURE}",))
        return explicit_capabilities_gate((*required, TAP_PRICE_CAPABILITY),
                                          capability_registry=scope["capability_registry"],
                                          capability_profile=scope["capability_profile"])
    if (not required or COMMITTED_MILL_PLAY_CAPABILITY not in required or scope["active_zone"] != "battlefield"
            or not has_exact_tap_price(scope["cost_schema"])):
        return DependencyGate(blockers=(f"mechanic:{TAP_MILL_PLAY_MECHANIC}",))
    return explicit_capabilities_gate(
        (*required, TAP_PRICE_CAPABILITY), capability_registry=scope["capability_registry"],
        capability_profile=scope["capability_profile"],
    )
