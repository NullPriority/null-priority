"""Ordered source-counter crossing rewards and the controller draw observer."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..counter_transition_model import COUNTER_TRANSITION_CAPABILITY, COUNTER_TRANSITION_EVENT
from ..graveyard_recycling_model import (
    GRAVEYARD_RECYCLING_OPERATION, GRAVEYARD_RECYCLING_CAPABILITY,
    HAND_GRAVEYARD_RECYCLING_CAPABILITY, GraveyardRecyclingSpec,
)
from ..replacement.immutable import FrozenMap
from .event_counter_threshold import (
    controller_draw_counter_condition, controller_draw_counter_effects, threshold_draw_gain_effects,
)


CAPABILITY = "trigger.result.source_counter_threshold_reset"
MECHANIC = "fixed-source-counter-threshold-reset"
DEPENDENCIES = (
    COUNTER_TRANSITION_CAPABILITY, CAPABILITY, "trigger.placement.apnap",
    "resolution.effect_sequence.fixed_clauses", GRAVEYARD_RECYCLING_CAPABILITY,
    HAND_GRAVEYARD_RECYCLING_CAPABILITY, "zone.draw.library_to_hand",
    "permanent.exile.effect", "zone.change.destination_replacement",
)


SACRIFICE_SUBSET_TEMPLATE = "source-sixth-plan-sacrifice-free-subset-hand-v1"


def sacrifice_subset_reward():
    from ..source_sacrifice_model import fixed_source_sacrifice_dependencies, sacrifice_for_free_subset_effect

    effect = sacrifice_for_free_subset_effect()
    return (SACRIFICE_SUBSET_TEMPLATE, COUNTER_TRANSITION_EVENT, source_counter_ordinal_condition("plan", 6),
            (effect,), fixed_source_sacrifice_dependencies(effect))


def require_sacrifice_subset(program, subscriptions=None):
    from .dependency_validators import require_exact_trigger_effects
    from ..source_sacrifice_model import SOURCE_SACRIFICE_FIELD, SOURCE_SACRIFICE_MECHANIC

    template, event, condition, effects, required = sacrifice_subset_reward()
    require_exact_trigger_effects(
        program, event, condition, effects, "A sacrifice and free subset need the committed sixth plan counter",
        required_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, SOURCE_SACRIFICE_MECHANIC),
    )
    if (subscriptions is not None or program.provenance.get("template_id") != template
            or {"intervening_condition", "one_or_more_event_batch"}.intersection(program.coverage)
            or any(type(row["value"]) is not int for row in program.event_condition["all"][-2:])
            or type(program.effects[0][SOURCE_SACRIFICE_FIELD]) is not int or program.effects[0]["tapped"] is not False):
        raise ValueError("The source payment must follow one committed counter crossing")
    return required


DRAW_COUNTER_TEMPLATE = "controller-draw-source-plus-one-counter-v1"
DRAW_GAIN_TEMPLATE = "source-tenth-plus-one-counter-draw-gain-v1"
DRAW_COUNTER_DEPENDENCIES = (
    "trigger.draw.put_plus1_counter_on_self", "trigger.event.normalized_card_draw",
    "trigger.effect.fixed_event", "trigger.placement.apnap", "counter.producer.fixed_effect",
    "counter.producer.fixed_event_trigger", "counter.placement.quantity_replacement",
)
DRAW_GAIN_DEPENDENCIES = (
    "trigger.tenth_plus1_counter.draw_five_gain_five", COUNTER_TRANSITION_CAPABILITY,
    "trigger.placement.apnap", "resolution.effect_sequence.fixed_clauses",
    "zone.draw.library_to_hand", "life.change.effect",
)


def source_counter_ordinal_condition(counter: str, ordinal: int) -> dict:
    """CR 122.7, evaluated once against a grouped committed source transition."""
    from ..counter_names import normalized_counter_name

    if type(ordinal) is not int or ordinal < 1:
        raise ValueError("A counter ordinal requires a positive integer")
    if type(counter) is not str or not counter or normalized_counter_name(counter) != counter:
        raise ValueError("A counter ordinal requires a canonical counter name")
    return {"all": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
        {"field": "counter", "op": "eq", "value": counter},
        {"field": "before", "op": "lt", "value": ordinal},
        {"field": "after", "op": "gte", "value": ordinal},
    ]}


_ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh",
             "eighth", "ninth", "tenth", "eleventh", "twelfth")
_RESET = ("when the {} {} counter is put on this artifact, shuffle your hand and graveyard "
          "into your library, then draw seven cards. exile this artifact.")
_RESET_TEMPLATE = "source-counter-threshold-hand-graveyard-reset-v1"


def printed_threshold_reset(line):
    """Bind the ordinal and kind only within the complete reset instruction."""
    text = " ".join(line.casefold().split())
    from .departure_counter_transfer import printed_counter_kind

    prefix, suffix = _RESET.split("{} {}")
    if not text.startswith(prefix) or not text.endswith(suffix):
        return None
    word, _, kind = text[len(prefix):-len(suffix)].partition(" ")
    if word in _ORDINALS and printed_counter_kind(kind):
        ordinal = _ORDINALS.index(word) + 1
        template = (_RESET_TEMPLATE if (kind, ordinal) == ("hour", 12)
                    else f"{_RESET_TEMPLATE}-{kind.replace(' ', '-')}-{ordinal}")
        return template, source_counter_ordinal_condition(kind, ordinal)
    return None


def _expected_condition(program):
    template = getattr(program, "provenance", {}).get("template_id")
    if not template or template == _RESET_TEMPLATE:
        return hour_threshold_condition()
    parsed = printed_threshold_reset(program.label.rsplit(" — ", 1)[-1])
    if parsed is None or parsed[0] != template:
        raise ValueError("Threshold reset differs from its printed source")
    return parsed[1]


def hour_threshold_condition():
    return source_counter_ordinal_condition("hour", 12)


def hour_threshold_effects():
    return (
        {"op": GRAVEYARD_RECYCLING_OPERATION, "recycling": GraveyardRecyclingSpec("controller", 2).to_dict(),
         "player": "$controller"},
        {"op": "draw", "player": "$controller", "count": 7, "private": True},
        {"op": "move_if_in_zone", "card": "$context.card", "from": "battlefield", "destination": "exile",
         "expected_object_identity": "$context.card_object_identity"},
    )


def _draw_counter_dependencies(program, subscriptions, *, reward):
    """A draw and a threshold are distinct triggers, each with a closed result."""
    if reward:
        template, event = DRAW_GAIN_TEMPLATE, COUNTER_TRANSITION_EVENT
        condition, effects = source_counter_ordinal_condition("+1/+1", 10), threshold_draw_gain_effects()
        required = DRAW_GAIN_DEPENDENCIES
    else:
        template, event = DRAW_COUNTER_TEMPLATE, "card.drawn"
        condition, effects = controller_draw_counter_condition(), controller_draw_counter_effects()
        required = DRAW_COUNTER_DEPENDENCIES
    if (
        program.provenance.get("template_id") != template or program.event != event
        or subscriptions is not None or program.active_zone != "battlefield"
        or not program.ability_id.startswith("trigger:") or program.target_schema is not None
        or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or {"intervening_condition", "one_or_more_event_batch"}.intersection(program.coverage)
        or FrozenMap(program.event_condition or {}) != FrozenMap(condition)
        or tuple(map(FrozenMap, program.effects)) != tuple(map(FrozenMap, effects))
        or any(type(actual[key]) is not type(value)
               for actual, expected in zip(program.effects, effects) for key, value in expected.items())
        or reward and any(type(row["value"]) is not int for row in program.event_condition["all"][-2:])
    ):
        raise ValueError("A source-counter trigger requires its exact event, subject and ordered results")
    return required


def counter_threshold_runtime_dependencies(program, subscriptions):
    template = getattr(program, "provenance", {}).get("template_id")
    dependencies = getattr(program, "capability_dependencies", ())
    if template == SACRIFICE_SUBSET_TEMPLATE:
        return require_sacrifice_subset(program, subscriptions)
    if template == DRAW_GAIN_TEMPLATE or DRAW_GAIN_DEPENDENCIES[0] in dependencies:
        return _draw_counter_dependencies(program, subscriptions, reward=True)
    if template == DRAW_COUNTER_TEMPLATE or DRAW_COUNTER_DEPENDENCIES[0] in dependencies:
        return _draw_counter_dependencies(program, subscriptions, reward=False)
    uses_transition = program.event == COUNTER_TRANSITION_EVENT or (
        subscriptions is not None and any(row.event == COUNTER_TRANSITION_EVENT for row in subscriptions.subscriptions)
    )
    if not uses_transition and CAPABILITY not in program.capability_dependencies:
        return ()
    condition = FrozenMap(program.event_condition or {})
    if (
        subscriptions is not None or (program.event, program.active_zone) != (COUNTER_TRANSITION_EVENT, "battlefield")
        or not program.ability_id.startswith("trigger:") or program.target_schema is not None
        or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or condition != FrozenMap(_expected_condition(program))
        or any(type(clause["value"]) is not int for clause in condition["all"][-2:])
        or tuple(FrozenMap(effect) for effect in program.effects) != tuple(FrozenMap(effect) for effect in hour_threshold_effects())
        or type(program.effects[0]["recycling"]["schema_version"]) is not int
        or program.effects[0]["recycling"]["include_hand"] is not True
        or type(program.effects[1]["count"]) is not int or type(program.effects[1]["private"]) is not bool
    ):
        raise ValueError("A counter threshold reset needs its sealed source crossing and complete ordered results")
    return DEPENDENCIES
