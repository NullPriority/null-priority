"""A controller casts another spell with convoke, then scries and draws."""

from ..rules import convoke_cast_triggers as owner
from .fixed_controller_effect_sequences import fixed_controller_effect_sequence_template
from .gated_node import build_gated_triggered_node


def trigger_node(*, node_id, line, material_line, span, capability_registry,
                 capability_profile, residuals):
    qualifier, separator, result = " ".join(material_line.casefold().split()).partition(", ")
    if (qualifier != "whenever you cast another spell that has convoke" or not separator
            or result != "scry 2, then draw a card."):
        return None
    sequence = fixed_controller_effect_sequence_template(result)
    if sequence is None or not owner.is_scry_then_draw(
        sequence.effects, sequence.target_schema, sequence.mechanic_ids
    ):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, residuals=residuals,
        capability_registry=capability_registry, capability_profile=capability_profile,
        dependencies=owner.DEPENDENCIES, template_id=owner.TEMPLATE,
        reason="The cast must have convoke and the private scry must finish before drawing",
        event="spell.cast", event_condition=owner.condition(), effects=sequence.effects,
        mechanics=("cr-603-handling-triggered-abilities", "trigger-event-normalized-spell-cast",
                   *sequence.mechanic_ids),
    )
