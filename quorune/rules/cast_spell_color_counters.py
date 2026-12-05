from __future__ import annotations

"""One fixed +1/+1 result using the original cast's live or last known spell colors."""

from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key


CAPABILITY = "counter.producer.current_or_last_known_cast_spell_colors"
FIELD = "cast_spell_color_counter_version"
LAST_COLORS = "last_known_cast_spell_colors"
MECHANIC = "fixed-cast-spell-color-count"
DEPENDENCIES = (CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event", "trigger.placement.apnap",
                "counter.producer.fixed_effect", "counter.producer.fixed_event_trigger", "counter.placement.quantity_replacement")


def condition():
    return {"field": "controller", "op": "eq", "value": "$source.controller"}


def effect():
    return {"op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1", "amount": 1,
            "source": "$source", FIELD: 1}


def runtime_dependencies(program, subscriptions=None):
    if CAPABILITY not in program.capability_dependencies and not contains_nested_key((program.effects, program.handlers), FIELD):
        return ()
    if (not native.original_cast_spell_color_program(program, subscriptions is not None)
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition())
            or not native.original_cast_spell_color_shape(program.effects[0], FIELD)
            or FrozenMap(program.effects[0]) != FrozenMap(effect())):
        raise ValueError("Cast-color counters require the exact source controller cast and its untargeted original source counters")
    return DEPENDENCIES


def _public_card_colors(host, card):
    return native.canonical_cast_spell_colors(host._effective_card_data(card).get("colors", ()))


def departure_color_updates(host, frames, departing):
    """Return prepared immutable updates for the existing departure transaction."""
    from .spell_cast_events import SpellCastEvent

    colors = {}
    updates = {}
    for item in frames:
        context = item.get("context", {})
        if context.get("event") != "spell.cast" or "event_context" not in context:
            continue
        pair = context.get("object_id"), context.get("logical_object_id")
        card = departing.get(pair)
        if card is None or card.zone != "stack":
            continue
        program = host.semantics.get(item.get("semantic_key")) if item.get("semantic_key") else None
        if program is None or CAPABILITY not in program.capability_dependencies:
            continue
        if not runtime_dependencies(program) or not host.semantic_program_is_current_trusted(program):
            raise ValueError("Spell color retention requires its original admitted triggered program")
        cast = SpellCastEvent.from_context(context["event_context"])
        if ((cast.stack_ref, cast.object_id, cast.logical_object_id, cast.card_ref)
                != (context.get("stack"), card.object_id, card.logical_object_id, card.ref)):
            raise ValueError("Retained spell colors refer to another spell incarnation")
        if pair not in colors:
            colors[pair] = _public_card_colors(host, card)
        updates[item["ref"]] = colors[pair]
    return updates


def pin_departing_spell_colors(host, spell):
    if spell.kind != "spell" or spell.card_object_id is None:
        return
    card = host.state.cards.get(spell.card_object_id)
    if card is None or card.zone != "stack":
        return
    stack = host.state.stack
    batches = getattr(host.state, "pending_trigger_batches", ())
    frames = [item.to_dict() for item in stack if item.context.get("stack") == spell.ref]
    for batch in batches:
        frames.extend(item.to_dict() for group in batch.groups for item in group.items
                      if item.payload.get("context", {}).get("stack") == spell.ref)
    updates = departure_color_updates(host, frames, {(card.object_id, card.logical_object_id): card})
    if not updates:
        return
    for item in stack:
        if item.ref in updates:
            item.context[LAST_COLORS] = list(updates[item.ref])
    from ..trigger_batches import PendingTriggerBatch
    from ..trigger_processing import replace_pending_trigger_batch

    for index, batch in enumerate(batches):
        if not any(item.ref in updates for group in batch.groups for item in group.items):
            continue
        data = batch.to_dict()
        for group in data["groups"]:
            for item in group["items"]:
                if item["ref"] in updates:
                    item["context"][LAST_COLORS] = list(updates[item["ref"]])
        replace_pending_trigger_batch(host, index, PendingTriggerBatch.from_dict(data))


def bind_cast_spell_color_counters(host, item, raw):
    from .spell_cast_events import SpellCastEvent

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or CAPABILITY not in program.capability_dependencies or not runtime_dependencies(program)
            or FrozenMap(raw) != FrozenMap(program.effects[0])):
        raise ValueError("Cast-color counters require their registered resolving trigger")
    original = SpellCastEvent.from_context(item.context.get("event_context"))
    if not native.original_cast_spell_color_item(item, original):
        raise ValueError("Cast-color counters lost their original normalized committed spell occurrence")
    stack_item = next((row for row in host.state.stack if row.ref == original.stack_ref), None)
    if stack_item is None:
        colors = native.canonical_cast_spell_colors(item.context.get(LAST_COLORS))
    else:
        card = host.state.cards.get(original.object_id)
        if (stack_item.kind != "spell" or stack_item.card_object_id != original.object_id or card is None
                or (card.zone, card.ref, card.logical_object_id) != ("stack", original.card_ref, original.logical_object_id)):
            raise ValueError("Cast-color counters changed their original spell incarnation")
        colors = _public_card_colors(host, card)
    if not colors:
        return None
    return {**{key: value for key, value in raw.items() if key != FIELD}, "amount": len(colors)}
