"""The fixed hand-and-graveyard reset after a source counter crosses its threshold."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..counter_transition_model import COUNTER_TRANSITION_CAPABILITY, COUNTER_TRANSITION_EVENT
from ..graveyard_recycling_model import (
    GRAVEYARD_RECYCLING_OPERATION, GRAVEYARD_RECYCLING_CAPABILITY,
    HAND_GRAVEYARD_RECYCLING_CAPABILITY, GraveyardRecyclingSpec,
)
from ..replacement.immutable import FrozenMap


CAPABILITY = "trigger.result.source_counter_threshold_reset"
MECHANIC = "fixed-source-counter-threshold-reset"
DEPENDENCIES = (
    COUNTER_TRANSITION_CAPABILITY, CAPABILITY, "trigger.placement.apnap",
    "resolution.effect_sequence.fixed_clauses", GRAVEYARD_RECYCLING_CAPABILITY,
    HAND_GRAVEYARD_RECYCLING_CAPABILITY, "zone.draw.library_to_hand",
    "permanent.exile.effect", "zone.change.destination_replacement",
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


def counter_threshold_runtime_dependencies(program, subscriptions):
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
