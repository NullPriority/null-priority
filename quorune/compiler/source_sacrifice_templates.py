"""Close one explicit source-self sacrifice without choosing a recipient."""
from . import regex_working_set as re

from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from ..source_sacrifice_model import SOURCE_SACRIFICE_MECHANIC, fixed_source_sacrifice_effect


def death_source_sacrifice_token_node(*, node_id, line, material_line, span, capability_registry,
                                      capability_profile, residuals):
    """A mandatory source sacrifice with one result, not a second reflexive trigger."""
    if " ".join(material_line.split()).casefold() != (
        "when a creature you control dies, sacrifice this enchantment. "
        "if you do, create four 1/1 colorless spirit creature tokens."
    ):
        return None
    from ..rules.source_sacrifice_shapes import controlled_creature_death_condition, sacrifice_token_dependencies
    from ..source_sacrifice_model import sacrifice_for_spirits_effect
    from .gated_node import build_gated_triggered_node

    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, residuals=residuals, event="permanent.graveyard",
        event_condition=controlled_creature_death_condition(), effects=(sacrifice_for_spirits_effect(),),
        mechanics=("cr-603-handling-triggered-abilities", "trigger-event-normalized-zone-change",
                   SOURCE_SACRIFICE_MECHANIC, "sacrifice", "cr-111-tokens"),
        template_id="controlled-death-source-sacrifice-fixed-spirits-v1",
        dependencies=sacrifice_token_dependencies(), capability_registry=capability_registry,
        capability_profile=capability_profile,
        reason="The controlled death requires an actual source sacrifice before creating tokens",
    )


def fixed_source_sacrifice_template(text, *, source_name, source_is_permanent):
    if source_is_permanent is not True:
        return None
    match = re.fullmatch(r'Sacrifice (?P<subject>.+?)\.?', ' '.join(text.split()), re.I)
    if match is None:
        return None
    subject = match['subject']
    if source_self_permanent_type(subject) is None and not SourceReferenceSpec(source_name).matches(subject):
        return None
    return ('fixed-source-sacrifice-v1', (fixed_source_sacrifice_effect(),), None,
            (SOURCE_SACRIFICE_MECHANIC, 'sacrifice'))
