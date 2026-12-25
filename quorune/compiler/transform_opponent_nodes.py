"""Lower a printed face's scoped choice and its chosen-player loss trigger."""

from . import regex_working_set as re
from .gated_node import build_gated_triggered_node
from .oracle_source_text import without_ability_word_label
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
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=PLAYER_LOST_GAME_EVENT,
        reason="The chosen-player win requires the exact transform and committed loss scope",
        template_id=TEMPLATE, effects=(transform_opponent_win_effect(),),
        event_condition=transform_opponent_win_condition(),
    )
