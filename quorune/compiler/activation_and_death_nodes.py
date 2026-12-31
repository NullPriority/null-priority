"""Closed source triggers for a committed activation or the source's own death."""

from ..rules.creature_ability_activation import (
    ARTIFACT_ABILITY_ACTIVATED, ARTIFACT_DAMAGE_REQUIREMENTS, artifact_activation_condition, artifact_activation_damage,
)
from ..rules.manifest_shapes import DEATH_MANIFEST_REQUIREMENTS, death_manifest_effect
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .gated_node import build_gated_triggered_node


def activation_or_death_node(*, node_id, line, material_line, span, source_name, capability_registry,
                             capability_profile, residuals):
    source = SourceReferenceSpec(source_name).regex_pattern
    text = " ".join(material_line.split())
    if re.fullmatch(
        rf"Whenever an opponent activates an ability of an artifact they control, (?:{source}|this creature) "
        r"deals 1 damage to that player\.", text, re.I,
    ):
        event, condition = ARTIFACT_ABILITY_ACTIVATED, artifact_activation_condition()
        effect, needs = artifact_activation_damage(), ARTIFACT_DAMAGE_REQUIREMENTS
        template, mechanics = "opposing-controlled-artifact-activation-damage-v1", ("cr-120-damage",)
    elif re.fullmatch(
        rf"When (?:{source}|this creature) dies, manifest a number of cards from the top of your library "
        r"equal to the number of counters on it\.", text, re.I,
    ):
        event, condition = "creature.dies.self", None
        effect, needs = death_manifest_effect(), DEATH_MANIFEST_REQUIREMENTS
        template, mechanics = "self-death-manifest-counter-total-v1", ("manifest", "cr-701-manifest")
    else:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=needs,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=event,
        reason="Source trigger requires its public occurrence and complete result",
        template_id=template, effects=(effect,), event_condition=condition,
        mechanics=("cr-603-handling-triggered-abilities", *mechanics),
    )
