from __future__ import annotations

"""Counter, damage and life results using the original cast's live or last known spell colors."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key


CAPABILITY = "counter.producer.current_or_last_known_cast_spell_colors"
FIELD = "cast_spell_color_counter_version"
LAST_COLORS = "last_known_cast_spell_colors"
MECHANIC = "fixed-cast-spell-color-count"
DEPENDENCIES = (CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event", "trigger.placement.apnap",
                "counter.producer.fixed_effect", "counter.producer.fixed_event_trigger", "counter.placement.quantity_replacement")


LIFE_CAPABILITY = "trigger.spell_cast.colored_gain_life_per_color_once_each_turn"
LIFE_FIELD = "cast_spell_color_life_version"
LIFE_DEPENDENCIES = (
    LIFE_CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "effect.choice.optional_fixed", "life.change.effect",
)


DAMAGE_CAPABILITY = "trigger.cast.noncreature_damage_each_opponent_spell_colors.current_or_last_known"
DAMAGE_FIELD = "cast_spell_color_damage_version"
DAMAGE_TEMPLATE = "controlled-noncreature-cast-color-damage-v1"
DAMAGE_DEPENDENCIES = (
    DAMAGE_CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.placement.apnap",
    "damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki",
)
COLOR_RESULTS = frozenset((CAPABILITY, LIFE_CAPABILITY, DAMAGE_CAPABILITY))


def damage_condition():
    return {"all": [condition(), {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}}]}


def damage_effect():
    return {"op": "damage_each_opponent", "source": "$source", DAMAGE_FIELD: 1}


def life_condition():
    return {"all": [condition(), {"field": "colors", "op": "contains_any", "value": list("WUBRG")}]}


def life_limit():
    from .trigger_limits import CAST_COLOR_LIFE_LIMIT_VERSION, OPTIONAL_RESULT_LIMIT_KIND, TriggerLimitSpec

    return TriggerLimitSpec(CAST_COLOR_LIFE_LIMIT_VERSION, OPTIONAL_RESULT_LIMIT_KIND).to_dict()


def _optional_life(amount):
    return {"op": "offer_optional_effect", "player": "$controller", "effects": [
        {"op": "life", "player": "$controller", "delta": amount},
    ]}


def life_effect():
    return {**_optional_life(1), LIFE_FIELD: 1}


def is_cast_color_life_program(program):
    return (
        (program.event, program.active_zone) == ("spell.cast", "battlefield")
        and not program.handlers
        # Registration constructs the provisional descriptor before trusted lowering.
        and (not program.requires_arbiter or program.trust_level == "provisional")
        and program.cost_schema is None and program.target_schema is None
        and CURRENT_ABILITY_FRAGMENT_COVERAGE in program.coverage
        and FrozenMap(program.trigger_limit or {}) == FrozenMap(life_limit())
        and FrozenMap(program.event_condition or {}) == FrozenMap(life_condition())
        and len(program.effects) == 1 and FrozenMap(program.effects[0]) == FrozenMap(life_effect())
        and type(program.effects[0][LIFE_FIELD]) is int
        and type(program.effects[0]["effects"][0]["delta"]) is int
    )


def condition():
    return {"field": "controller", "op": "eq", "value": "$source.controller"}


def effect():
    return {"op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1", "amount": 1,
            "source": "$source", FIELD: 1}


def runtime_dependencies(program, subscriptions=None):
    if (DAMAGE_CAPABILITY in program.capability_dependencies
            or contains_nested_key((program.effects, program.handlers), DAMAGE_FIELD)):
        if (not native.original_cast_spell_color_program(program, subscriptions is not None)
                or not program.ability_id.startswith("trigger:") or program.destination is not None
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                or {"intervening_condition", "one_or_more_event_batch"}.intersection(program.coverage)
                or FrozenMap(program.event_condition or {}) != FrozenMap(damage_condition())
                or not native.original_cast_spell_color_shape(program.effects[0], DAMAGE_FIELD)
                or FrozenMap(program.effects[0]) != FrozenMap(damage_effect())):
            raise ValueError("Cast-color damage requires one controlled noncreature cast and its untargeted source")
        return DAMAGE_DEPENDENCIES
    if LIFE_CAPABILITY in program.capability_dependencies or contains_nested_key((program.effects, program.handlers), LIFE_FIELD):
        if subscriptions is not None or program.requires_arbiter or not is_cast_color_life_program(program):
            raise ValueError("Optional cast-color life requires one controlled colored cast and one limited result")
        from .trigger_limits import trigger_limit_capabilities

        return trigger_limit_capabilities(program.trigger_limit)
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
        if program is None or not COLOR_RESULTS.intersection(program.capability_dependencies):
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


def _original_spell_colors(host, item, raw, capability):
    from .spell_cast_events import SpellCastEvent

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or capability not in program.capability_dependencies or not runtime_dependencies(program)
            or FrozenMap(raw) != FrozenMap(program.effects[0])):
        raise ValueError("Cast-color results require their registered resolving trigger")
    original = SpellCastEvent.from_context(item.context.get("event_context"))
    if not native.original_cast_spell_color_item(item, original):
        raise ValueError("Cast-color results lost their original normalized committed spell occurrence")
    if capability == DAMAGE_CAPABILITY:
        if (original.schema_version < 2 or "creature" in original.types
                or original.types != tuple(item.context.get("types", ()))
                or original.colors != tuple(item.context.get("colors", ()))
                or original.controller != item.context.get("player")
                or type(raw.get(DAMAGE_FIELD)) is not int):
            raise ValueError("Damage requires the original noncreature cast and public spell facts")
    if capability == LIFE_CAPABILITY and (not original.colors or tuple(item.context.get("colors", ())) != original.colors):
        raise ValueError("The original spell must have been colored at cast time")
    stack_item = next((row for row in host.state.stack if row.ref == original.stack_ref), None)
    if stack_item is None:
        retained = item.context.get(LAST_COLORS)
        colors = native.canonical_cast_spell_colors(retained)
        if capability in (LIFE_CAPABILITY, DAMAGE_CAPABILITY):
            card = host.state.cards.get(original.object_id)
            if list(retained) != list(colors) or (card and card.zone == "stack" and card.logical_object_id == original.logical_object_id):
                raise ValueError("Invalid last known spell colors or stale stack reference")
    else:
        if capability in (LIFE_CAPABILITY, DAMAGE_CAPABILITY) and LAST_COLORS in item.context:
            raise ValueError("A live spell cannot supply last known colors")
        card = host.state.cards.get(original.object_id)
        if (stack_item.kind != "spell" or stack_item.card_object_id != original.object_id or card is None
                or (card.zone, card.ref, card.logical_object_id) != ("stack", original.card_ref, original.logical_object_id)):
            raise ValueError("Cast-color results changed their original spell incarnation")
        colors = _public_card_colors(host, card)
    return colors


def bind_cast_spell_color_damage(host, item, raw):
    colors = _original_spell_colors(host, item, raw, DAMAGE_CAPABILITY)
    # The spell supplies the amount only. The permanent remains the damage
    # source, including when the ability resolves after the permanent leaves.
    return {"op": "damage_each_opponent", "source": "$source", "amount": len(colors)} if colors else None


def bind_cast_spell_color_life(host, item, raw):
    colors = _original_spell_colors(host, item, raw, LIFE_CAPABILITY)
    return _optional_life(len(colors)) if colors else None


def bind_cast_spell_color_counters(host, item, raw):
    colors = _original_spell_colors(host, item, raw, CAPABILITY)
    if not colors:
        return None
    return {**{key: value for key, value in raw.items() if key != FIELD}, "amount": len(colors)}
