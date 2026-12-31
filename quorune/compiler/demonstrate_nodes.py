"""Lower intrinsic Demonstrate and its creature-spell grant with separate source spans."""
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


_CAST_DEMONSTRATE_GRANT = re.compile(
    r"Creature spells you cast have (?P<grant>demonstrate)\."
    r"(?: \(Whenever you cast a creature spell, you may copy it\. "
    r"If you do, choose an opponent to also copy it\. Each copy becomes a token\.\))?",
    re.IGNORECASE,
)


def battlefield_demonstrate_grant_nodes(
    *, record, face_id, node_id, line, span, printed_card_types,
    capability_registry, capability_profile, residuals,
):
    """Compile the static carrier together with its non-intrinsic cast trigger body."""
    from dataclasses import replace
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE, GrantedTriggeredAbilitySpec
    from ..rules.demonstrate import BattlefieldDemonstrateGrantHandler, BattlefieldDemonstrateGrantSpec
    from .attached_granted_ability_nodes import GRANTED_TRIGGERED_ABILITY_KIND, attached_granted_program_ability_id
    from .static_runtime_nodes import runtime_handler_node

    match = _CAST_DEMONSTRATE_GRANT.fullmatch(line)
    if match is None or "creature" not in printed_card_types:
        return None
    keyword = match["grant"]
    start, end = match.span("grant")
    child_span = replace(span, start=span.start + start, end=span.start + end)
    child = demonstrate_keyword_node(
        node_id=f"{node_id}:granted", line=keyword, material_line=keyword, span=child_span,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, mechanics=("demonstrate",),
    )
    kind = GRANTED_TRIGGERED_ABILITY_KIND
    ability_id = attached_granted_program_ability_id(kind=kind, face_id=face_id, line=span.line)
    spec = BattlefieldDemonstrateGrantSpec(
        GrantedTriggeredAbilitySpec(ability_id, f"{record.oracle_id}:{ability_id}", "spell.cast", "Demonstrate"),
    )
    handler = BattlefieldDemonstrateGrantHandler()
    descriptor = {"handler_id": handler.handler_id, "schema_version": handler.schema_version,
                  "event": handler.event, "requires_complete_card_program": True, "grant": spec.to_dict()}
    outer = runtime_handler_node(
        node_id=node_id, line=line, span=span,
        compiled=("battlefield-demonstrate-grant-v1", descriptor, handler.capability_dependencies),
        kind="static_ability", event=handler.event, active_zone="battlefield",
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason="Battlefield Demonstrate requires the live stack grant and its independent Demonstrate body",
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    return outer, replace(child, kind=kind, runtime_coverage=())
