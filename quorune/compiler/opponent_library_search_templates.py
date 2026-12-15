"""Bind exact sequential results to a committed opponent own-library search."""

from . import regex_working_set as re
from .fixed_public_event_trigger_bindings import FixedPublicEventBindingSpec
from ..rules.source_references import SourceReferenceSpec
from ..rules.opponent_library_search import (
    LIBRARY_SEARCHED_EVENT, OPPONENT_OWN_LIBRARY_SEARCH_CAPABILITY, OPPONENT_OWN_LIBRARY_SEARCH_CONDITION,
    OPPONENT_SEARCH_LIFE_DRAW_DEPENDENCIES, opponent_library_search_counter_draw_effects,
    opponent_library_search_life_draw_effects, OPPONENT_SEARCH_SACRIFICE_LIFE_DEPENDENCIES,
    opponent_library_search_sacrifice_life_effects,
)


_VARIANT = "opponent_own_library_search_counter_draw"
_TEMPLATE = "opponent-own-library-search-counter-draw-v1"
_LIFE_DRAW_VARIANT = "opponent_own_library_search_life_draw"
_LIFE_DRAW_TEMPLATE = "opponent-own-library-search-life-draw-v1"
_LIFE_DRAW_TEXT = "you gain 1 life and draw a card."
_SACRIFICE_LIFE_VARIANT = "opponent_own_library_search_sacrifice_life"
_SACRIFICE_LIFE_TEMPLATE = "opponent-own-library-search-sacrifice-life-v1"
_TRIGGER = re.compile(r"Whenever an opponent searches their library, (?P<body>.+)", re.IGNORECASE)
_RESULT = re.compile(r"put a \+1/\+1 counter on (?P<source>.+?) and draw a card\.", re.IGNORECASE)


def opponent_library_search_binding_spec(text, *, card_name):
    from ..native_rules import native

    material = " ".join(text.split())
    trigger = _TRIGGER.fullmatch(material)
    if trigger is None:
        return None
    if native.native_searcher_sacrifice_creature_and_life_text(material):
        return FixedPublicEventBindingSpec(
            event=LIBRARY_SEARCHED_EVENT, variant=_SACRIFICE_LIFE_VARIANT, body=trigger["body"],
            template_id=_SACRIFICE_LIFE_TEMPLATE, mechanic="trigger-event-normalized-public-action",
            condition=OPPONENT_OWN_LIBRARY_SEARCH_CONDITION, capabilities=OPPONENT_SEARCH_SACRIFICE_LIFE_DEPENDENCIES,
        )
    if trigger["body"].casefold() == _LIFE_DRAW_TEXT:
        return FixedPublicEventBindingSpec(
            event=LIBRARY_SEARCHED_EVENT, variant=_LIFE_DRAW_VARIANT, body=trigger["body"],
            template_id=_LIFE_DRAW_TEMPLATE, mechanic="trigger-event-normalized-public-action",
            condition=OPPONENT_OWN_LIBRARY_SEARCH_CONDITION,
            capabilities=OPPONENT_SEARCH_LIFE_DRAW_DEPENDENCIES,
        )
    result = _RESULT.fullmatch(trigger["body"])
    if result is None or not SourceReferenceSpec(card_name).matches(result["source"]):
        return None
    return FixedPublicEventBindingSpec(
        event=LIBRARY_SEARCHED_EVENT, variant=_VARIANT, body=trigger["body"],
        template_id=_TEMPLATE, mechanic="trigger-event-normalized-public-action",
        condition=OPPONENT_OWN_LIBRARY_SEARCH_CONDITION,
        capabilities=(OPPONENT_OWN_LIBRARY_SEARCH_CAPABILITY, "counter.producer.fixed_effect",
                      "zone.draw.library_to_hand"),
    )


def library_observer_binding_spec(text, *, card_name):
    from .opponent_library_shuffle_templates import opponent_library_shuffle_binding_spec

    return (opponent_library_search_binding_spec(text, card_name=card_name)
            or opponent_library_shuffle_binding_spec(text))


def opponent_library_search_result(binding, body):
    if binding.event.value != LIBRARY_SEARCHED_EVENT or body != binding.body:
        return None
    if binding.variant == _VARIANT:
        return _TEMPLATE, opponent_library_search_counter_draw_effects(), None, ()
    if binding.variant == _SACRIFICE_LIFE_VARIANT:
        return _SACRIFICE_LIFE_TEMPLATE, opponent_library_search_sacrifice_life_effects(), None, ()
    if binding.variant == _LIFE_DRAW_VARIANT and body.casefold() == _LIFE_DRAW_TEXT:
        return _LIFE_DRAW_TEMPLATE, opponent_library_search_life_draw_effects(), None, ()
    return None
