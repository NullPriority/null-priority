"""Compiler bridge for the paid revealed hand-source land movement family."""

from ..rules.revealed_hand_zone_move import MECHANIC, SPEC_VERSION, revealed_hand_entry_node_capabilities
from ..self_zone_move_followups import compiled_self_entry
from .dependency_gate import DependencyGate, explicit_capabilities_gate


def compiled_activated_self_zone_move(spec):
    if spec.schema_version != SPEC_VERSION:
        return compiled_self_entry(spec)
    return "activated-revealed-hand-land-entry-v1", (spec.effect(),), ("self-zone-move", MECHANIC)


def revealed_hand_entry_activation_gate(**scope):
    if MECHANIC not in scope["mechanics"]:
        return None
    required = revealed_hand_entry_node_capabilities(
        effects=scope["effects"], target_schema=scope["target_schema"], mechanic_ids=scope["mechanics"],
    )
    if not required or scope["active_zone"] != "hand":
        return DependencyGate(blockers=(f"mechanic:{MECHANIC}",))
    return explicit_capabilities_gate(
        required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
    )


def _hand_manifest_activation_gate(**scope):
    from ..manifest import MANIFEST_HAND_CAPABILITY
    from ..rules.manifest_shapes import hand_manifest_activation_capabilities

    if not any(effect.get("op") == "manifest_card" and effect.get("mode") == "hand" for effect in scope["effects"]):
        return None
    required = hand_manifest_activation_capabilities(**{
        key: scope[key] for key in ("effects", "target_schema", "active_zone", "cost_schema")
    })
    if not required:
        return DependencyGate(blockers=(f"capability:{MANIFEST_HAND_CAPABILITY}",))
    return explicit_capabilities_gate(
        required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
    )


def activated_result_dependency_gate(**scope):
    from .activation_paid_sacrifice_results import activation_result_dependency_gate
    from .experience_results import experience_draw_damage_activation_gate
    from ..rules.attacker_cadet import ACTIVATION_MECHANIC as CADET_HASTE, activation_node_capabilities

    from .hand_or_top_reveal_activation import hand_or_top_reveal_gate

    from ..rules.narset_discard_reflexive import MECHANIC as NARSET_DISCARD, node_capabilities

    if CADET_HASTE in scope["mechanics"]:
        required = activation_node_capabilities(scope["effects"], scope["target_schema"], scope["mechanics"])
        if not required or scope["active_zone"] != "battlefield" or scope["cost_schema"].get("text") != "{4}":
            return DependencyGate(blockers=(f"mechanic:{CADET_HASTE}",))
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )
    from ..rules.activated_draw_loss_empty_library_win import (
        MECHANIC as DRAW_LOSS_EMPTY_WIN,
        node_capabilities as draw_loss_empty_win_capabilities,
    )
    if DRAW_LOSS_EMPTY_WIN in scope["mechanics"]:
        required = draw_loss_empty_win_capabilities(scope["effects"], scope["target_schema"], scope["mechanics"])
        if not required or scope["active_zone"] != "battlefield":
            return DependencyGate(blockers=(f"mechanic:{DRAW_LOSS_EMPTY_WIN}",))
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )
    if NARSET_DISCARD in scope["mechanics"]:
        required = node_capabilities(scope["effects"], scope["target_schema"], scope["mechanics"])
        if not required or scope["active_zone"] != "battlefield":
            return DependencyGate(blockers=(f"mechanic:{NARSET_DISCARD}",))
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )
    return (revealed_hand_entry_activation_gate(**scope) or hand_or_top_reveal_gate(**scope)
            or _hand_manifest_activation_gate(**scope)
            or experience_draw_damage_activation_gate(**scope) or activation_result_dependency_gate(**scope))
