"""Lower a source ordinal threshold only from its complete printed clause."""

from ..counter_transition_model import COUNTER_TRANSITION_EVENT
from ..rules.counter_threshold_reset import (
    DRAW_COUNTER_DEPENDENCIES, DRAW_COUNTER_TEMPLATE, DRAW_GAIN_DEPENDENCIES, DRAW_GAIN_TEMPLATE,
    DEPENDENCIES, MECHANIC, hour_threshold_effects, printed_threshold_reset, source_counter_ordinal_condition,
)
from ..rules.event_counter_threshold import (
    controller_draw_counter_condition, controller_draw_counter_effects, threshold_draw_gain_effects,
)
from ..rules.source_references import SourceReferenceSpec
from .gated_node import build_gated_triggered_node


_DRAW = "whenever you draw a card, put a +1/+1 counter on {}."
_CROSSING = "when the tenth +1/+1 counter is put on {}, you draw five cards and gain 5 life."


def _draw_placement(text, name):
    """Use the normal controller-draw binding and pin the compiled effect to the source incarnation."""
    from .counter_placement_templates import fixed_counter_placement_effect_template
    from .event_counter_results import public_event_source_counter_result
    from .fixed_counter_trigger_nodes import fixed_counter_trigger_binding

    def placement(body, *, card_name):
        result = fixed_counter_placement_effect_template(body, card_name=card_name)
        return result.compiled() if result else (None, (), None, ())

    binding = fixed_counter_trigger_binding(text, card_name=name)
    if (binding is None or binding.event.value != "card.drawn"
            or binding.event_condition != controller_draw_counter_condition()):
        return None
    result = public_event_source_counter_result(
        binding, binding.body, effect_template=placement, card_name=name, accepted_variants=("controller_card_draw",),
    )
    if not result or result[0][1] != controller_draw_counter_effects():
        return None
    return (DRAW_COUNTER_TEMPLATE, binding.event.value, binding.event_condition, result[0][1], DRAW_COUNTER_DEPENDENCIES)


def _source_reward(text, card_name):
    """Recognize whole clauses, including a coordinated title's shortened name (CR 201.5)."""
    text = " ".join(text.casefold().split())
    if text == (
        "when the sixth plan counter is put on this enchantment, sacrifice it. "
        "if you do, exile the top four cards of your library. you may cast any number of spells "
        "from among them without paying their mana costs. put the rest into your hand."
    ):
        from ..rules.counter_threshold_reset import sacrifice_subset_reward

        return sacrifice_subset_reward()
    if not text.startswith(("whenever you draw a card,", "when the tenth +1/+1 counter")):
        return None
    names = ["this creature"]
    if card_name:
        ref = SourceReferenceSpec(card_name)
        full = ref.full_name.casefold()
        leading, join, title = full.partition(" and the ")
        if join and leading and title:
            # Only the coordinated short name needs special handling. Ordinary
            # self references belong to the fixed counter event compiler.
            if text == _DRAW.format(leading):
                return _draw_placement(text, leading)
            names.extend((full, leading))
        else:
            names.extend(name.casefold() for name in ref.display_names)
    for name in names:
        if text == _CROSSING.format(name):
            return (DRAW_GAIN_TEMPLATE, COUNTER_TRANSITION_EVENT, source_counter_ordinal_condition("+1/+1", 10),
                    threshold_draw_gain_effects(), DRAW_GAIN_DEPENDENCIES)
    return None


def counter_threshold_reset_node(*, node_id, line, material_line, span, capability_registry,
                                 capability_profile, residuals, card_name=None):
    reward = _source_reward(material_line, card_name)
    if reward is not None:
        from ..rules.counter_threshold_reset import SACRIFICE_SUBSET_TEMPLATE
        from ..source_sacrifice_model import SOURCE_SACRIFICE_MECHANIC

        template, event, condition, effects, dependencies = reward
        return build_gated_triggered_node(
            node_id=node_id, line=line, span=span, dependencies=dependencies,
            capability_registry=capability_registry, capability_profile=capability_profile,
            residuals=residuals, event=event, template_id=template, effects=effects, event_condition=condition,
            reason="A draw or counter crossing requires its committed event and complete result",
            mechanics=("cr-603-handling-triggered-abilities", "cr-122-counters",
                       *((SOURCE_SACRIFICE_MECHANIC, "sacrifice") if template == SACRIFICE_SUBSET_TEMPLATE else ())),
        )
    parsed = printed_threshold_reset(material_line)
    if parsed is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=COUNTER_TRANSITION_EVENT,
        reason="Counter threshold reset requires the committed crossing and complete ordered effects",
        template_id=parsed[0], effects=hour_threshold_effects(), event_condition=parsed[1],
        mechanics=("cr-603-handling-triggered-abilities", MECHANIC),
    )
