"""Closed complete intrinsic Gravestorm keyword and printed reminder."""
from . import regex_working_set as re

_REMINDER = re.compile(
    r'When you cast this spell, copy it for each permanent put into a graveyard'
    r'(?: from the battlefield)? this turn\.'
    r'(?: You may choose new targets for the copies\.)?', re.I)


def is_gravestorm_line(line):
    text = ' '.join(line.strip().split())
    match = re.fullmatch(r'Gravestorm(?: \((?P<reminder>[^()]+)\))?\.?', text, re.I)
    return bool(match is not None and (match['reminder'] is None or _REMINDER.fullmatch(match['reminder'])))


def gravestorm_keyword_node(*, node_id, line, material_line, span, capability_registry,
        capability_profile, residuals, mechanics=()):
    from ..rules.gravestorm import GRAVESTORM_DEPENDENCIES, gravestorm_instruction, gravestorm_condition
    if mechanics != ('gravestorm',) or not is_gravestorm_line(line) or not is_gravestorm_line(material_line):
        return None
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=GRAVESTORM_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='spell.cast',
        reason='Gravestorm requires the complete permanent-death journal and canonical cast-spell copies',
        template_id='gravestorm-intrinsic-cast-v1', effects=(gravestorm_instruction(),), active_zone='stack',
        event_condition=gravestorm_condition(),
        mechanics=('gravestorm', 'trigger-event-normalized-spell-cast', 'cr-603-handling-triggered-abilities'),
    )
