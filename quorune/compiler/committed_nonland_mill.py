from __future__ import annotations

"""Lower one complete grouped public Mill counter trigger and the shared Rad result."""

from ..rules.committed_nonland_mill import (
    MILL_EVENT, MILL_MECHANIC, MILL_VARIANT, committed_mill_counter_effect,
    committed_mill_counter_target_schema, committed_mill_trigger_condition,
    MILL_DRAW_COUNTER_VARIANT, MILL_DRAW_COUNTER_MECHANIC, MILL_DRAW_COUNTER_DEPS, committed_mill_draw_counter_effects,
    MILL_CREATURE_EVENT, MILL_CREATURE_VARIANT, MILL_CREATURE_MECHANIC, MILL_CREATURE_DEPS,
    committed_creature_mill_condition, committed_creature_mill_token_effect,
)
from .fixed_public_event_trigger_bindings import _spec


_MILL_HEAD = "whenever one or more nonland cards are milled, "
_MILL_BODY = ("put a +1/+1 counter on each of up to x target creatures, "
              "where x is the number of nonland cards milled this way.")


_DRAW_COUNTER_BODY = "draw a card, then put a +1/+1 counter on this creature."
_CREATURE_HEAD = "whenever a player mills one or more creature cards, "
_CREATURE_BODY = "you create a 1/1 black horror creature token."


def committed_nonland_mill_binding_spec(material_line):
    normalized = " ".join(material_line.split())
    phrase = normalized.casefold()
    if phrase == _MILL_HEAD + _DRAW_COUNTER_BODY:
        return _spec(MILL_EVENT, MILL_DRAW_COUNTER_VARIANT, normalized[len(_MILL_HEAD):],
                     "fixed-committed-nonland-mill-draw-counter-v1", MILL_MECHANIC,
                     condition=committed_mill_trigger_condition(), capabilities=MILL_DRAW_COUNTER_DEPS)
    label = "hive mind — "
    material = normalized[len(label):] if phrase.startswith(label) else normalized
    if material.casefold() == _CREATURE_HEAD + _CREATURE_BODY:
        return _spec(MILL_CREATURE_EVENT, MILL_CREATURE_VARIANT, material[len(_CREATURE_HEAD):],
                     "fixed-committed-player-creature-mill-v1", MILL_CREATURE_MECHANIC,
                     condition=committed_creature_mill_condition(), capabilities=MILL_CREATURE_DEPS)
    if phrase != _MILL_HEAD + _MILL_BODY:
        return None
    return _spec(MILL_EVENT, MILL_VARIANT, normalized[len(_MILL_HEAD):],
                 "fixed-committed-nonland-mill-counter-trigger-v1", MILL_MECHANIC,
                 condition=committed_mill_trigger_condition())


def committed_nonland_mill_counter_result(binding, body):
    if body == binding.body:
        variant = (binding.event.value, binding.variant, body.casefold())
        if variant == (MILL_EVENT, MILL_DRAW_COUNTER_VARIANT, _DRAW_COUNTER_BODY):
            return ("committed-nonland-mill-draw-counter-v1", committed_mill_draw_counter_effects(), None,
                    (MILL_MECHANIC, MILL_DRAW_COUNTER_MECHANIC, "cr-121-drawing-a-card", "cr-122-counters"))
        if variant == (MILL_CREATURE_EVENT, MILL_CREATURE_VARIANT, _CREATURE_BODY):
            return ("committed-creature-mill-horror-v1", (committed_creature_mill_token_effect(),), None,
                    (MILL_CREATURE_MECHANIC, "cr-111-tokens"))
    if (binding.variant != MILL_VARIANT or binding.event.value != MILL_EVENT
            or body != binding.body or body.casefold() != _MILL_BODY):
        return None
    from ..rules.counter_target_set_shapes import QUANTIFIED_COUNTER_MECHANIC

    return ("committed-nonland-mill-counter-targets-v1", (committed_mill_counter_effect(),),
            committed_mill_counter_target_schema(),
            ("cr-122-counters", "cr-115-targets", QUANTIFIED_COUNTER_MECHANIC, MILL_MECHANIC))


def source_enters_attacks_rad_result(binding, body):
    if (binding.variant != "source_enters_or_attacks" or binding.active_zone != "battlefield"
            or body != binding.body or body.casefold() != "each player gets a rad counter."):
        return None
    from .counter_placement_templates import fixed_player_counter_placement_effect_template

    template = fixed_player_counter_placement_effect_template(body)
    return template.compiled() if template is not None else None
