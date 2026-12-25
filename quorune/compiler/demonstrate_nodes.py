"""Consume the entire intrinsic Demonstrate keyword, including its printed reminder."""
from . import regex_working_set as re

_REMINDER = re.compile(
    r"When you cast this spell, you may copy it\. If you do, choose an opponent to also copy it\."
    r"(?: Players may choose new targets for their copies\.)?", re.I)


def is_demonstrate_line(line):
    text=' '.join(line.strip().split())
    match=re.fullmatch(r'Demonstrate(?: \((?P<reminder>[^()]+)\))?\.?',text,re.I)
    return bool(match is not None and (match['reminder'] is None or _REMINDER.fullmatch(match['reminder'])))


def demonstrate_keyword_node(*,node_id,line,material_line,span,capability_registry,
        capability_profile,residuals,mechanics=()):
    from ..rules.demonstrate import (
        DEMONSTRATE_DEPENDENCIES,demonstrate_instruction,demonstrate_condition,
    )
    if mechanics!=('demonstrate',) or not is_demonstrate_line(material_line) or not is_demonstrate_line(line):
        return None
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEMONSTRATE_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='spell.cast',
        reason='Demonstrate requires its current cast snapshot, canonical copies and principal-bound copy choices',
        template_id='demonstrate-intrinsic-cast-v1', effects=(demonstrate_instruction(),), active_zone='stack',
        event_condition=demonstrate_condition(),
        mechanics=('demonstrate', 'trigger-event-normalized-spell-cast', 'cr-603-handling-triggered-abilities'),
    )
