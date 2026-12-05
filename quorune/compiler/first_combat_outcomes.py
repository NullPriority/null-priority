from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..rules import first_combat_outcomes as rules
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def first_combat_outcome_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    from_attack = native.matches_first_attack_combat_untap(material_line)
    if not from_attack and not native.matches_power_combat_untap(material_line):
        return None
    event, template, condition, required = (
        ("creature.attacks", rules.ATTACK_TEMPLATE, rules.attack_condition(), rules.ATTACK_DEPENDENCIES) if from_attack
        else (rules.DAMAGE_EVENT, rules.DAMAGE_TEMPLATE, rules.damage_condition(), rules.DAMAGE_DEPENDENCIES)
    )
    gate = explicit_capabilities_gate(required, capability_registry=capability_registry, capability_profile=capability_profile)
    blockers = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="The original combat and exact untap scope need their occurrence and turn-ordinal owners",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    coverage = ((CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch", "intervening_condition")
                if from_attack else (CURRENT_ABILITY_FRAGMENT_COVERAGE,))
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone="battlefield", event=event, event_condition=condition,
        effects=(rules.combat_effect(from_attack=from_attack),), lowerable=True, exact=not blockers,
        template_id=template, runtime_coverage=coverage, residual_ids=blockers,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None)
