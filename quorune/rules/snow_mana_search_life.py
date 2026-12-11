"""Search before rewarding snow mana units actually spent to cast the original spell."""

from ..cast_event_amounts import CAST_LOCKED_AMOUNT_FIELD
from ..library_search_model import (
    DISJUNCTIVE_LIBRARY_SEARCH_CAPABILITY_ID, DISJUNCTIVE_LIBRARY_SEARCH_MECHANIC_ID,
    FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID,
    SEARCH_ALTERNATIVES, FixedCountedLibrarySearchTemplate,
)
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key


FIELD = "committed_snow_mana_search_life"
TEMPLATE = "fixed-counted-search-and-snow-mana-life-v1"
MECHANIC = "search-and-committed-snow-mana-life"
CAPABILITY = "mana.result.snow_spent_search_life"
DEPENDENCIES = (
    CAPABILITY, "life.change.effect",
    FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, DISJUNCTIVE_LIBRARY_SEARCH_CAPABILITY_ID,
)


def effects():
    selector = FrozenMap({SEARCH_ALTERNATIVES: [
        {"types_any": ["artifact", "battle", "creature", "enchantment", "land", "planeswalker"], "supertypes": ["snow"]},
        {"supertypes": ["legendary"]},
        {"types": ["enchantment"], "subtypes_any": ["saga"]},
    ]})
    search = FixedCountedLibrarySearchTemplate(1, False, selector, "hand", True).effect()
    return search, {"op": "life", "player": "$controller", "delta": 1, FIELD: 1}


def template(text):
    if native.is_committed_snow_mana_search_life_text(" ".join(text.split())):
        return TEMPLATE, effects(), None, (
            FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID, DISJUNCTIVE_LIBRARY_SEARCH_MECHANIC_ID, MECHANIC,
        )
    return None


def node_dependencies(proposed, target_schema, mechanics):
    if (target_schema is None and MECHANIC in mechanics and len(proposed) == 2
            and type(proposed[1].get(FIELD)) is int and type(proposed[1].get("delta")) is int
            and native.native_turn_result_fields(proposed, target_schema, effects(), None)):
        FixedCountedLibrarySearchTemplate.from_effect(proposed[0])
        return DEPENDENCIES
    return ()


def runtime_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and program.provenance.get("template_id") != TEMPLATE
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    required = node_dependencies(program.effects, program.target_schema, program.coverage)
    if not required or not native.native_closed_turn_result(
        program, ("spell:", "resolve", "stack"), (effects(), None, None), (MECHANIC,), TEMPLATE,
    ):
        raise ValueError("Snow mana life requires the original complete search followed by its cast payment")
    return required


def is_closed(program):
    try:
        required = runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def capture(host, program, item, card, mana_allocations):
    if program is None or program.provenance.get("template_id") != TEMPLATE:
        return
    native.check_new_cast_locked_amount_native(
        item, card, host.semantic_program_is_current_trusted(program) and is_closed(program),
    )
    item.context[CAST_LOCKED_AMOUNT_FIELD] = native.cast_locked_amount_receipt(
        item.ref, card.logical_object_id, item.semantic_key, item.controller, item.context.get("cast_origin"),
        native.count_committed_snow_mana(mana_allocations),
    )


def bind(host, item, effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or FrozenMap(effect) != FrozenMap(effects()[1])
            or not host.semantic_program_is_current_trusted(program) or not is_closed(program)):
        raise ValueError("Snow mana life requires its trusted original resolving spell")
    native.check_resolving_cast_locked_amount_native(item, program, effect, True)
    return native.bind_cast_snow_mana_life(
        item, host.state.cards.get(item.card_object_id), host.state.stack,
    )
