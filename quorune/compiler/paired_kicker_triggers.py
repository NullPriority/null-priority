"""Compile a spell's own intervening paid-kicker trigger."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.paired_kicker_triggers import TEMPLATE, paired_kicker_trigger_condition, paired_kicker_trigger_dependencies
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .exile_templates import targeted_exile_effect_template
from .ir_model import OracleNode, append_residual
from .return_to_hand_templates import targeted_return_to_hand_effect_template


_CLAUSE = re.compile(
    r"When you cast this spell, if it was kicked with its "
    r"(?P<price>(?:\{[1-9][0-9]*\}|\{[WUBRGC]\})+) kicker, (?P<body>.+)",
    re.I,
)


def paired_kicker_trigger_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    match = _CLAUSE.fullmatch(" ".join(material_line.split()))
    if match is None:
        return None
    body = targeted_exile_effect_template(match["body"]) or targeted_return_to_hand_effect_template(match["body"])
    if body is None:
        return None
    _, effects, target_schema, mechanics = body.compiled()
    required = paired_kicker_trigger_dependencies(effects, target_schema)
    if not required:
        return None
    gate = explicit_capabilities_gate(
        required, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="An independently paid kicker trigger requires its source cast receipt and original target",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, event="spell.cast", active_zone="stack",
        event_condition=paired_kicker_trigger_condition(match["price"].upper()), lowerable=True, exact=not blocked,
        effects=effects, target_schema=target_schema, template_id=TEMPLATE,
        mechanics=("cr-603-handling-triggered-abilities", *mechanics),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"), residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
