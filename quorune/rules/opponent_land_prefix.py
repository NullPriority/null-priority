from __future__ import annotations

"""Seal each opponent's exact visible reveal boundary before any object moves."""

from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects
from .library_selection import LibrarySelectionObjectIdentity


OPERATION = "opponent_land_prefix_to_graveyard"
CAPABILITY = "library.reveal.opponents_prefix_through_land_to_graveyard"
TEMPLATE = "controlled-cast-opponents-land-prefix-to-graveyard-v1"
PREFIXES = "original_revealed_prefixes"
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "library.select.reveal_until_controller", "zone.graveyard.ordered_simultaneous_arrival",
)


def effect():
    return {"op": OPERATION, "schema_version": 1, "controller": "$controller"}


def condition():
    return {"field": "controller", "op": "eq", "value": "$source.controller"}


def opponent_land_prefix_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not any(row.get("op") == OPERATION for row in nested_effects(program.effects))):
        return ()
    if ((program.event, program.active_zone) != ("spell.cast", "battlefield")
            or program.provenance.get("template_id") != TEMPLATE or len(program.effects) != 1
            or program.target_schema is not None or program.cost_schema is not None or program.trigger_limit is not None
            or program.handlers or program.requires_arbiter
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition())
            or type(program.effects[0].get("schema_version")) is not int
            or FrozenMap(program.effects[0]) != FrozenMap(effect())):
        raise ValueError("The opposing library prefixes require their original controller cast trigger")
    return DEPENDENCIES


def _read_prefixes(host, controller):
    def is_land(object_id):
        card = host.state.cards[object_id]
        return "land" in host._type_parts(host._effective_card_data(card)["type_line"])[0]

    return tuple(
        {"owner": player, "rows": [
            LibrarySelectionObjectIdentity(card.object_id, card.logical_object_id, card.ref).to_dict()
            for card in (host.state.cards[object_id] for object_id in native.read_through_first_library_land(
                tuple(reversed(host.state.players[player].zones["library"])), is_land,
            ))
        ]}
        for player in host.apnap_order() if player != controller
    )


def bind_opponent_land_prefix(host, item, raw_effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.context.get("currently_resolving") is not True or item.context.get("event") != "spell.cast"
            or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
            or program is None or CAPABILITY not in program.capability_dependencies
            or not opponent_land_prefix_dependencies(program) or not host.semantic_program_is_current_trusted(program)):
        raise ValueError("Public opponent prefixes require their original resolving trigger")
    if FrozenMap(raw_effect) == FrozenMap(effect()):
        return {**raw_effect, "controller": item.controller, PREFIXES: _read_prefixes(host, item.controller)}
    if ({key: value for key, value in raw_effect.items()
         if key not in {PREFIXES, "prefix_published", "orders", "replacement_selections", "player"}}
            != {**effect(), "controller": item.controller}
            or FrozenMap({"prefixes": raw_effect[PREFIXES]}) != FrozenMap({"prefixes": _read_prefixes(host, item.controller)})):
        raise ValueError("The opposing library reveal changed its committed boundary before movement")
    return raw_effect
