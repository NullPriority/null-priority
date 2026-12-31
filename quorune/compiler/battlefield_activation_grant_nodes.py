"""Source-spanned live grants from represented activation catalogs."""

from . import regex_working_set as re
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.activation.battlefield_grants import (
    BATTLEFIELD_CREATURE_ACTIVATION_GRANT_CAPABILITY, GRAVEYARD_CREATURE_ACTIVATION_GRANT_CAPABILITY,
    CONTROLLER_GRAVEYARD_ARTIFACT_GRANT_CAPABILITY, CONTROLLER_GRAVEYARD_ARTIFACT_GRANT_TEMPLATE,
    OPPONENT_CREATURE_ACTIVATION_GRANT_CAPABILITY, battlefield_activation_grant_descriptor,
    controller_graveyard_artifact_grant_descriptor, graveyard_activation_grant_descriptor,
    opponent_activation_grant_descriptor,
)
from ..rules.source_references import SourceReferenceSpec
from .oracle_source_text import without_ability_word_label
from .static_runtime_nodes import runtime_handler_node


def battlefield_activation_grant_node(*, source_name, node_id, line, material_line, span,
                                      capability_registry, capability_profile, residuals):
    normalized = material_line.casefold()
    if "all activated abilities of" not in normalized:
        return None
    source = SourceReferenceSpec(source_name)
    subject = rf"(?:{source.regex_pattern}|this creature)"
    if re.fullmatch(
        rf"As long as {subject} is on the battlefield, it has all activated abilities of all creature cards in all graveyards\.",
        material_line, re.I,
    ):
        compiled = ("all-graveyards-creature-activation-grant-v1", graveyard_activation_grant_descriptor(),
                    GRAVEYARD_CREATURE_ACTIVATION_GRANT_CAPABILITY)
    elif re.fullmatch(
        rf"As long as {subject} is on the battlefield, it has all activated abilities of all artifact cards in your graveyard\.",
        without_ability_word_label(material_line) or "", re.I,
    ):
        compiled = (CONTROLLER_GRAVEYARD_ARTIFACT_GRANT_TEMPLATE, controller_graveyard_artifact_grant_descriptor(),
                    CONTROLLER_GRAVEYARD_ARTIFACT_GRANT_CAPABILITY)
    elif re.fullmatch(
        rf"{subject} has all activated abilities of creatures you control that don['’]t have the same name as this creature\.",
        material_line, re.I,
    ):
        compiled = ("different-name-battlefield-creature-activation-grant-v1", battlefield_activation_grant_descriptor(),
                    BATTLEFIELD_CREATURE_ACTIVATION_GRANT_CAPABILITY)
    elif re.fullmatch(
        rf"{subject} has all activated abilities of all creatures your opponents control\. "
        r"You may spend mana as though it were mana of any color to activate those abilities\.",
        material_line, re.I,
    ):
        compiled = ("opponent-battlefield-creature-activation-grant-v1", opponent_activation_grant_descriptor(),
                    (OPPONENT_CREATURE_ACTIVATION_GRANT_CAPABILITY, "mana.spending.as_though"))
    else:
        return None
    return runtime_handler_node(node_id=node_id, line=line, span=span, compiled=compiled,
        kind='static_ability', event='characteristics.evaluate', runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        dependency_reason="Live activation grants require the current Layer 6 and donor rebinding owners.")
