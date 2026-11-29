"""Lower a printed face's scoped choice and its chosen-player loss trigger."""

from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual
from .oracle_source_text import without_ability_word_label
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..player_result_events import PLAYER_LOST_GAME_EVENT
from ..rules.source_references import SourceReferenceSpec
from ..rules.transform_opponent_designation import descriptor_for_face
from ..rules.transform_opponent_win import DEPENDENCIES, TEMPLATE, transform_opponent_win_condition, transform_opponent_win_effect


def printed_transform_opponent_descriptor(record, face_name, line):
    match = re.fullmatch(
        r"As this (?:creature|permanent) transforms into (?P<face>.+), choose an opponent\.",
        line.strip(), re.I,
    )
    if (match is None or not face_name or record.layout != "transform" or len(record.faces) != 2
            or not SourceReferenceSpec(face_name).matches(match["face"])):
        return None
    return descriptor_for_face(face_name)


def transform_opponent_win_node(*, record, face_name, node_id, line, material_line, span,
                                capability_registry, capability_profile, residuals):
    text = without_ability_word_label(material_line) or material_line
    if text.casefold() != "when the chosen player loses the game, you win the game.":
        return None
    face = next((item for item in record.faces if item.get("name") == face_name), None)
    if face is None or sum(printed_transform_opponent_descriptor(record, face_name, row) is not None
                           for row in face["oracle_text"].splitlines()) != 1:
        return None
    gate = explicit_capabilities_gate(DEPENDENCIES, capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    pending = ()
    if gate.blockers:
        pending = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
            reason="The chosen-player win requires the exact transform and committed loss scope",
            blockers=gate.blockers),)
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone="battlefield", event=PLAYER_LOST_GAME_EVENT,
        event_condition=transform_opponent_win_condition(), effects=(transform_opponent_win_effect(),),
        lowerable=True, exact=not pending, template_id=TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), residual_ids=pending,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
