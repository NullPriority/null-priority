"""Lower the opposing end-step metric only with its fixed public/private result."""

from dataclasses import replace

from . import regex_working_set as re
from .fixed_public_event_trigger_bindings import FixedPublicEventBindingSpec
from .qualified_zone_event_bindings import public_binding_from_spec
from ..rules.opposing_end_step_advantage import (
    COVERAGE, DEPENDENCIES, DEFENDING_LAND_CAPABILITY, DEFENDING_LAND_COVERAGE,
    defending_land_advantage_condition, opposing_end_step_advantage_condition,
)

_END_STEP = "at the beginning of each opponent's end step"
_TAPPED_SEARCH = re.compile(
    r"you may search your library for a basic (?:plains|island|swamp|mountain|forest) card, "
    r"put it onto the battlefield tapped, then shuffle\."
)


def _zero_life_counter_binding(match):
    from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding, FixedCounterTriggerEvent
    from ..rules import opponent_end_step_zero_life_counter as counter

    binding = public_binding_from_spec(
        FixedPublicEventBindingSpec(
            event="step.begin", variant=counter.VARIANT, body=match["body"],
            template_id=counter.TEMPLATE, mechanic="cr-603-handling-triggered-abilities",
            condition=counter.opponent_end_step(), capabilities=counter.DEPENDENCIES,
        ), binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent,
    )
    return replace(binding, public_state_condition=counter.CONDITION)


def opposing_end_step_advantage_binding(match):
    if (match["prefix"].casefold() == "whenever this vehicle attacks"
            and match["condition"].casefold() == "defending player controls more lands than you"
            and _TAPPED_SEARCH.fullmatch("you may " + match["body"].casefold())):
        from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding, FixedCounterTriggerEvent

        return public_binding_from_spec(
            FixedPublicEventBindingSpec(
                event="creature.attacks", variant=DEFENDING_LAND_COVERAGE, body=match["body"],
                template_id="defending-player-land-advantage-search-v1",
                mechanic="trigger-event-normalized-public-action",
                condition=defending_land_advantage_condition(),
                capabilities=(DEFENDING_LAND_CAPABILITY, *DEPENDENCIES[1:]),
            ), binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent,
        )
    if match["prefix"].casefold().replace("’", "'") != _END_STEP:
        return None
    comparison = match["condition"].casefold()
    body = match["body"].casefold()
    if comparison == "you didn't lose life this turn" and re.fullmatch(r"you may put .+ counters? on .+\.", body):
        return _zero_life_counter_binding(match)
    if comparison == "that player controls more creatures than you" and body.startswith("create "):
        metric = "creature_count"
    elif comparison == "that player controls more lands than you" and _TAPPED_SEARCH.fullmatch(body):
        metric = "land_count"
    else:
        return None
    from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding, FixedCounterTriggerEvent

    return public_binding_from_spec(
        FixedPublicEventBindingSpec(
            event="step.begin", variant=COVERAGE, body=match["body"],
            template_id="opposing-end-step-count-advantage-v1",
            mechanic="cr-603-handling-triggered-abilities",
            condition=opposing_end_step_advantage_condition(metric),
            capabilities=DEPENDENCIES,
        ),
        binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent,
    )
