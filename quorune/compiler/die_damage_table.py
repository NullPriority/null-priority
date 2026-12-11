"""Compile the complete printed three-row creature-damage table."""

from ..rules.die_damage_table import DEPENDENCIES, creature_damage_table_effect
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import thaw_value
from ..rules.die_roll_token_count import (
    ATTACK_TREASURE_MECHANIC, ATTACK_TREASURE_TEMPLATE, SOURCE_ATTACK_CONDITION,
    attack_d20_treasure_effect, die_token_count_node_capabilities,
)
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan


def compile_die_damage_table_face(
    *, face_id, face_name, oracle_text, material_rows, capability_registry, capability_profile,
):
    if len(material_rows) != 4 or capability_registry is None:
        return None
    named = SourceReferenceSpec(face_name).regex_pattern
    rows = (
        r"Roll a d20\.",
        rf"1[—–]9 \| {named} deals 3 damage to each creature\.",
        rf"10[—–]19 \| You may choose a creature\. {named} deals 3 damage to each creature not chosen this way\.",
        rf"20 \| {named} deals 6 damage to each creature your opponents control\.",
    )
    if any(re.fullmatch(pattern, row[1].strip(), re.I) is None for pattern, row in zip(rows, material_rows, strict=True)):
        return None
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    if gate.blockers or gate.closure is None:
        return None
    span = SourceSpan(material_rows[0][2].start, material_rows[-1][2].end, material_rows[0][2].line)
    node = OracleNode(
        node_id=f"{face_id}:n1", kind="spell_ability", text=oracle_text[span.start:span.end], span=span,
        active_zone="stack", event="resolve", lowerable=True, exact=True,
        template_id="d20-creature-damage-table-v1", effects=(creature_damage_table_effect(),),
        mechanics=("cr-120-damage",), capability_dependencies=gate.capabilities,
        capability_closure=gate.closure.reachable, capability_profile=gate.closure.profile,
        capability_fingerprint=gate.closure.fingerprint,
    )
    return OracleFaceIR(face_id=face_id, face_name=face_name, oracle_text=oracle_text, nodes=(node,), residuals=())


def compile_attack_treasure_table_face(
    *, face_id, face_name, oracle_text, material_rows, capability_registry, capability_profile,
):
    if len(material_rows) != 4 or capability_registry is None:
        return None
    if not material_rows[0][1].casefold().startswith("whenever this creature attacks"):
        return None
    from _quorune_rules_native import OutcomeTemplates

    if not OutcomeTemplates.attack_treasure_d20_table([row[1].strip() for row in material_rows]):
        return None
    effects = (attack_d20_treasure_effect(),)
    required = die_token_count_node_capabilities(effects, None, (ATTACK_TREASURE_MECHANIC,), None)
    gate = explicit_capabilities_gate(
        (*required, "trigger.effect.fixed_event", "trigger.event.normalized_public_action", "trigger.placement.apnap"),
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    if gate.blockers or gate.closure is None:
        return None
    span = SourceSpan(material_rows[0][2].start, material_rows[-1][2].end, material_rows[0][2].line)
    node = OracleNode(
        node_id=f"{face_id}:n1", kind="triggered_ability", text=oracle_text[span.start:span.end], span=span,
        active_zone="battlefield", event="creature.attacks", event_condition=thaw_value(SOURCE_ATTACK_CONDITION),
        lowerable=True, exact=True, template_id=ATTACK_TREASURE_TEMPLATE, effects=effects,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, ATTACK_TREASURE_MECHANIC),
        mechanics=("cr-603-handling-triggered-abilities", "cr-111-tokens", ATTACK_TREASURE_MECHANIC),
        capability_dependencies=gate.capabilities, capability_closure=gate.closure.reachable,
        capability_profile=gate.closure.profile, capability_fingerprint=gate.closure.fingerprint,
    )
    return OracleFaceIR(face_id=face_id, face_name=face_name, oracle_text=oracle_text, nodes=(node,), residuals=())
