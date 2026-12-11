"""Exact self-block extra combat and paid turn requirement lowering."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..rules.source_blocked_combat import (
    BLOCKED_EXTRA_COMBAT_TEMPLATE, MUST_BLOCK_SOURCE_CAPABILITY, MUST_BLOCK_SOURCE_MECHANIC, MUST_BLOCK_SOURCE_TEMPLATE,
    blocked_extra_combat_condition, blocked_extra_combat_dependencies, blocked_extra_combat_effect,
    must_block_source_activation_capabilities, must_block_source_effect, must_block_source_price,
)
from ..rules.source_references import SourceReferenceSpec
from .activated_costs import activated_ability_cost
from .dependency_gate import DependencyGate, explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def blocked_extra_combat_node(*, node_id, line, material_line, span, card_name, capability_registry,
                              capability_profile, residuals):
    subject = native.source_blocked_extra_combat_subject(" ".join(material_line.split()))
    if subject is None or not SourceReferenceSpec(card_name).matches(subject):
        return None
    gate = explicit_capabilities_gate(blocked_extra_combat_dependencies(),
        capability_registry=capability_registry, capability_profile=capability_profile)
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="The blocked source requires a committed blocking occurrence and its controlled extra combat effect",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="creature.becomes_blocked", event_condition=blocked_extra_combat_condition(), effects=(blocked_extra_combat_effect(),),
        lowerable=True, exact=not blocked, residual_ids=blocked, template_id=BLOCKED_EXTRA_COMBAT_TEMPLATE,
        mechanics=("fixed-extra-combat-after-untap", "trigger-event-normalized-public-action", "cr-603-handling-triggered-abilities"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)


def must_block_source_activation(ability, text, *, source_name, public_timing):
    subject = native.must_be_blocked_each_combat_subject(" ".join(text.split()))
    if (subject is None or not SourceReferenceSpec(source_name).matches(subject)
            or public_timing is not None or ability.zones != ("battlefield",) or ability.mana_ability
            or ability.sorcery_speed or ability.activation_conditions or ability.activation_limit is not None
            or not must_block_source_price(activated_ability_cost(ability))):
        return None
    return (MUST_BLOCK_SOURCE_TEMPLATE, (must_block_source_effect(),), None,
            (MUST_BLOCK_SOURCE_MECHANIC, "cr-509-declare-blockers-step", "cr-611-continuous-effects"))


def must_block_source_activation_gate(**scope):
    if MUST_BLOCK_SOURCE_MECHANIC not in scope["mechanics"]:
        return None
    required = must_block_source_activation_capabilities(**{
        key: scope[key] for key in ("effects", "target_schema", "mechanics", "active_zone", "cost_schema")
    })
    if not required:
        return DependencyGate(blockers=(f"capability:{MUST_BLOCK_SOURCE_CAPABILITY}",))
    return explicit_capabilities_gate(required, capability_registry=scope["capability_registry"],
                                      capability_profile=scope["capability_profile"])
