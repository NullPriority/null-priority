"""Compile a spell's own intervening paid-kicker trigger."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.paired_kicker_triggers import TEMPLATE, paired_kicker_trigger_condition, paired_kicker_trigger_dependencies
from . import regex_working_set as re
from .gated_node import build_gated_triggered_node
from .exile_templates import targeted_exile_effect_template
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
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=required, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals, event='spell.cast',
        reason='An independently paid kicker trigger requires its source cast receipt and original target',
        template_id=TEMPLATE, effects=effects, active_zone='stack',
        event_condition=paired_kicker_trigger_condition(match['price'].upper()), target_schema=target_schema,
        mechanics=('cr-603-handling-triggered-abilities', *mechanics),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, 'intervening_condition'),
    )
