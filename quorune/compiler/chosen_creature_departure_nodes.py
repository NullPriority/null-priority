"""Lower the complete creature-selection and departure-transform pair."""

from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.chosen_creature_departure import (
    LINKED_CREATURE_REQUIREMENTS,
    linked_creature_choice_instruction,
    linked_creature_departure_condition,
    linked_creature_transform_effect,
)
from ..rules.source_references import SourceReferenceSpec
from ..rules.transform_capability_shapes import TRIGGERED_SOURCE_TRANSFORM_MECHANIC
from ..spell_history_transform_model import SPELL_HISTORY_TRANSFORM_COVERAGE


def linked_creature_pair_material(record, rows, *, source_name, card_types):
    if record.layout != "transform" or "creature" not in card_types:
        return {}
    source = rf"(?:{SourceReferenceSpec(source_name).regex_pattern}|this creature)"
    choose = re.compile(
        rf"(?:[^—]+ — )?When {source} enters, choose a creature an opponent controls\. "
        rf"Until end of turn, creatures other than {source} and the chosen creature get -2/-2\.",
        re.I,
    )
    leave = re.compile(rf"When the chosen creature leaves the battlefield, transform {source}\.", re.I)
    entries = [span.start for _, text, span in rows if choose.fullmatch(text)]
    exits = [span.start for _, text, span in rows if leave.fullmatch(text)]
    if len(entries) != 1 or len(exits) != 1 or entries[0] >= exits[0]:
        return {}
    return {entries[0]: "choose", exits[0]: "leave"}


def linked_creature_trigger_node(*, phase, node_id, line, span, capability_registry, capability_profile, residuals):
    choosing = phase == "choose"
    gate = explicit_capabilities_gate(
        LINKED_CREATURE_REQUIREMENTS, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="The linked creature pair requires selection, fixed characteristic and departure owners.",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    mechanics = ("cr-603-handling-triggered-abilities", "cr-607-linked-abilities")
    coverage = (CURRENT_ABILITY_FRAGMENT_COVERAGE,)
    if not choosing:
        mechanics = (*mechanics, "cr-701-transform", TRIGGERED_SOURCE_TRANSFORM_MECHANIC)
        coverage = (*coverage, "fixed-typed-event-effect-trigger", SPELL_HISTORY_TRANSFORM_COVERAGE)
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="permanent.enter.self" if choosing else "permanent.leave",
        event_condition=None if choosing else linked_creature_departure_condition(),
        effects=(linked_creature_choice_instruction() if choosing else linked_creature_transform_effect(),),
        lowerable=True, exact=not blocked, template_id=f"linked-creature-{phase}-v1",
        runtime_coverage=coverage, mechanics=mechanics, residual_ids=blocked, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def source_linked_exile_node(*, phase, node_id, line, material_line, span, oracle_id, face_id,
                             capability_registry, capability_profile, residuals):
    from .borg_assimilation import node as borg_assimilation_node

    context = dict(node_id=node_id, line=line, span=span, capability_registry=capability_registry,
                   capability_profile=capability_profile, residuals=residuals)
    result = borg_assimilation_node(material_line=material_line, oracle_id=oracle_id, face_id=face_id, **context)
    if result is None and phase:
        return linked_creature_trigger_node(phase=phase, **context)
    return result
