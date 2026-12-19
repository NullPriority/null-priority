"""Compile one complete controller cast-triggered public opponent prefix."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..rules import opponent_land_prefix as rules
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .fixed_numbers import fixed_number
from .ir_model import OracleNode, append_residual

_COMBAT_TARGET_LAND_PREFIX = re.compile(
    r"^Whenever (?P<subject>.+?) deals combat damage to a player, that player reveals cards from the top "
    r"of their library until they reveal (?P<count>one|two|three|four|five|six|seven|eight|nine|ten|[1-9][0-9]*) "
    r"land cards?, then puts those cards into their graveyard\.$",
    re.IGNORECASE,
)


def opponent_land_prefix_node(*, node_id, line, material_line, span, card_name="",
                              capability_registry, capability_profile, residuals):
    if native.matches_opponent_land_prefix_trigger(material_line):
        gate = explicit_capabilities_gate(rules.DEPENDENCIES, capability_registry=capability_registry,
                                         capability_profile=capability_profile)
        blockers = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
            reason="All opponent prefixes require their complete public reveal and simultaneous movement authority",
            blockers=gate.blockers),) if gate.blockers else ()
        closure = gate.closure
        return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
            event="spell.cast", event_condition=rules.condition(), effects=(rules.effect(),), lowerable=True,
            exact=not blockers, template_id=rules.TEMPLATE, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            residual_ids=blockers, capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None)
    match = _COMBAT_TARGET_LAND_PREFIX.fullmatch(" ".join(material_line.split()))
    if match is None:
        return None
    subject = match["subject"].strip()
    if subject.casefold() != "this creature" and (not card_name or not SourceReferenceSpec(card_name).matches(subject)):
        return None
    land_count = fixed_number(match["count"])
    if land_count is None or land_count < 1:
        return None
    gate = explicit_capabilities_gate(rules.TARGET_DEPENDENCIES, capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    blockers = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="Combat target land prefix requires complete public reveal and simultaneous movement authority",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="damage.dealt.self", event_condition=rules.target_condition(),
        effects=(rules.target_effect(land_count),), lowerable=True,
        exact=not blockers, template_id=rules.TARGET_TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        residual_ids=blockers, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
