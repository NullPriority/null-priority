"""The source-spanned extra die replacement and its retained-roll observer."""

from . import regex_working_set as re
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.retained_die_roll import (
    REPLACEMENT_CAPABILITY, REPLACEMENT_EVENT, RETAINED_EVENT, TRIGGER_CAPABILITY,
    TRIGGER_TEMPLATE, replacement_descriptor, source_counter_condition, source_counter_effect,
    ROLL_EVENT, TOKEN_TEMPLATE, retained_token_dependencies,
    CLASS_DICE_TARGET_MECHANICS, CLASS_DICE_TARGET_TEMPLATE, class_dice_target_dependencies, class_dice_target_result,
)
from ..rules.source_references import SourceReferenceSpec
from .gated_node import build_gated_triggered_node
from .static_runtime_nodes import runtime_handler_node


def extra_die_replacement_node(*, material_line, **scope):
    if " ".join(material_line.casefold().split()) != (
        "if you would roll one or more dice, instead roll that many dice plus one and ignore the lowest roll."
    ):
        return None
    return runtime_handler_node(
        **scope, compiled=("controller-extra-die-ignore-lowest-v1", replacement_descriptor(), REPLACEMENT_CAPABILITY),
        kind="replacement_effect", event=REPLACEMENT_EVENT, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason="Extra dice require their current controller-scoped replacement authority",
    )


def retained_dice_counter_node(*, node_id, line, material_line, span, card_name,
                              capability_registry, capability_profile, residuals):
    source = re.fullmatch(r"Whenever you roll one or more dice, put a \+1/\+1 counter on (.+?)\.",
                          material_line, re.IGNORECASE)
    if source is not None and (SourceReferenceSpec(card_name).matches(source[1])
                               or source[1].casefold() == "this creature"):
        template = TRIGGER_TEMPLATE
        target_schema, effects = None, (source_counter_effect(),)
        mechanics = ("cr-603-handling-triggered-abilities",)
        required = (TRIGGER_CAPABILITY, "counter.producer.fixed_effect", "trigger.placement.apnap")
    elif creation := re.fullmatch(r"Whenever you roll one or more dice, (create .+\.)",
                                  material_line, re.IGNORECASE):
        from .token_templates import fixed_token_creation_effect_template

        token = fixed_token_creation_effect_template(creation[1])
        if token is None or token.template_id != "create-fixed-creature-token-v2":
            return None
        template = TOKEN_TEMPLATE
        target_schema, effects = token.target_schema, (token.effect,)
        mechanics = ("cr-603-handling-triggered-abilities", *token.mechanics)
        required = retained_token_dependencies(effects, target_schema, mechanics)
        if not required:
            return None
    else:
        from ..native_rules import native

        if not native.native_class_dice_target_menace_text(material_line):
            return None
        template = CLASS_DICE_TARGET_TEMPLATE
        target_schema, effects = class_dice_target_result()
        mechanics = ("cr-603-handling-triggered-abilities", *CLASS_DICE_TARGET_MECHANICS)
        required = class_dice_target_dependencies()
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=required,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=ROLL_EVENT if template == TOKEN_TEMPLATE else RETAINED_EVENT,
        reason="Retained dice require the controller's occurrence and the complete triggered effect",
        template_id=template, effects=effects, event_condition=source_counter_condition(),
        target_schema=target_schema, mechanics=mechanics,
    )
