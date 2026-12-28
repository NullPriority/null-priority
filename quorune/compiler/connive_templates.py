from __future__ import annotations

"""Full-consumption fixed Connive grammar with exact recipient bindings."""

from . import regex_working_set as re
from ..connive import FixedConniveSpec, connive_effect, CONNIVE_MECHANIC
from ..rules.source_references import SourceReferenceSpec
from .fixed_numbers import fixed_number


def fixed_connive_effect_template(text: str, *, source_name: str, source_is_permanent: bool | None = None,
                                 allow_source_pronoun: bool = False):
    match=re.fullmatch(r'(?P<subject>.+?) connives?(?: (?P<count>[0-9]+|one|two|three|four|five))?\.?',text.strip(),re.I)
    if match is None:return None
    subject=match['subject'];schema=None
    if subject.casefold() in {'it','he','she'} and not allow_source_pronoun:return None
    if subject.casefold() in {'this creature','this permanent','it','he','she'} or SourceReferenceSpec(source_name).matches(subject):
        if source_is_permanent is not True:return None
        card='$source';player='$source.connive_controller'
    elif subject.casefold() in {'target creature','target creature you control'}:
        card='$target.0';player='$target.current_controller.0'
        schema={'zones':['battlefield'],'categories':['permanent'],'types_any':['creature'],'count':1}
        if subject.casefold().endswith('you control'):schema['controller_relation']='you'
    elif subject.casefold().startswith('target '):
        from ..creature_subtypes import canonical_creature_subtype
        from .direct_target import direct_permanent_target_spec

        spec_target = direct_permanent_target_spec(subject)
        if (
            spec_target is None
            or len(spec_target.subtypes_any) != 1
            or canonical_creature_subtype(spec_target.subtypes_any[0]) is None
            or spec_target.controller_relation not in {'any', 'you'}
            or spec_target.types_any or spec_target.types_all or spec_target.types_none
            or spec_target.subtypes_none or spec_target.supertypes_any or spec_target.supertypes_none
            or spec_target.keywords_all or spec_target.keywords_none
            or spec_target.colors_any or spec_target.colors_none or spec_target.colorless is not None
            or spec_target.color_count_min is not None or spec_target.color_count_equal is not None
            or spec_target.mana_value_min is not None or spec_target.mana_value_max is not None
            or spec_target.mana_value_equal is not None or spec_target.numeric_characteristic is not None
            or spec_target.state_predicate is not None or spec_target.source_exclusion
            or spec_target.token is not None or spec_target.commander is not None
            or spec_target.combat_state is not None or spec_target.damage_history is not None
            or spec_target.controller_seat is not None or spec_target.controller_controls_island
            or spec_target.power_at_most_controlled_islands or spec_target.characteristic_forms_any
            or spec_target.has_activated_tap_cost
        ):
            return None
        card='$target.0';player='$target.current_controller.0'
        schema=spec_target.to_target_schema()
    else:return None
    try:spec=FixedConniveSpec(fixed_number(match['count']) if match['count'] else 1)
    except ValueError:return None
    return ('fixed-connive-v1',(connive_effect(spec,card=card,player=player),),schema,
            (CONNIVE_MECHANIC, 'cr-115-targets') if schema is not None else (CONNIVE_MECHANIC,))


def combat_keyword_connive_node(*, card_name, material_line, **source):
    """Bind the keyword and its pronoun to one announced permanent."""
    text = " ".join(material_line.split())
    if text.casefold() != (
        "at the beginning of combat on your turn, target villain you control gains menace until end of turn. "
        "it connives."
    ):
        return None
    from ..rules.condition_schema_common import controller_step_condition
    from ..rules.connive_capability_shapes import COMBAT_CONNIVE_TEMPLATE, combat_connive_dependencies
    from .fixed_target_effect_sequences import fixed_target_characteristics_effect_template
    from .gated_node import build_gated_triggered_node

    clause = text.partition(", ")[2].rsplit(". ", 1)[0]
    grant = fixed_target_characteristics_effect_template(clause, extended=True)
    subject = clause.casefold().partition(" gains ")[0]
    action = fixed_connive_effect_template(f"{subject} connives.", source_name=card_name)
    if grant is None or action is None:
        return None
    _, grants, schema, grant_mechanics = grant.compiled()
    _, instructions, recipient, action_mechanics = action
    if schema != recipient:
        return None
    effects = (*grants, *instructions)
    mechanics = tuple(dict.fromkeys(("cr-603-handling-triggered-abilities", *grant_mechanics, *action_mechanics)))
    required = combat_connive_dependencies(effects, schema, mechanics)
    if not required:
        return None
    return build_gated_triggered_node(
        **source, event="step.begin", template_id=COMBAT_CONNIVE_TEMPLATE, effects=effects,
        event_condition=controller_step_condition("beginning_combat"), target_schema=schema,
        dependencies=required,
        mechanics=mechanics, reason="The original controlled Villain gains menace before it connives",
    )
