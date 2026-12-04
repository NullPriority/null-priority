"""A committed Aura spell qualifies through a live modified permanent target."""

from __future__ import annotations

from ..bestow import BESTOW_CAPABILITY_ID, BESTOW_CAST_OPTION_ID
from ..replacement.immutable import immutable_fingerprint
from ..selection.target_query import current_spell_target_subjects
from .spell_cast_events import SpellCastEvent, SpellCastEventError, _uses_cast_condition_field


CAPABILITY = "trigger.effect.modified_aura_cast_draw"
FIELD = "controller_cast_aura_targeting_modified_permanent"
DEPENDENCIES = (
    CAPABILITY, BESTOW_CAPABILITY_ID, "target.revalidate_resolution", "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap", "zone.draw.library_to_hand",
)


def modified_aura_cast_condition():
    return {"field": FIELD, "op": "truthy", "value": True}


def modified_aura_cast_effect():
    return {"op": "draw", "player": "$controller", "count": 1, "private": True}


def modified_aura_cast_holds(host, condition, context, source):
    if immutable_fingerprint(condition) != immutable_fingerprint(modified_aura_cast_condition()):
        raise SpellCastEventError("Modified Aura cast requires its exact closed trigger condition")
    cast = SpellCastEvent.from_context(context)
    if (source.zone != "battlefield" or source.phased_out or source.controller != cast.controller
            or not cast.targets):
        return False
    card = host.state.cards.get(cast.object_id)
    item = next((entry for entry in host.state.stack if entry.ref == cast.stack_ref), None)
    if (card is None or card.zone != "stack" or card.ref != cast.card_ref
            or card.logical_object_id != cast.logical_object_id
            or item is None or item.kind != "spell" or item.card_object_id != card.object_id
            or item.controller != cast.controller or tuple(item.targets) != cast.targets):
        return False
    # Bestow's committed alternative already binds the Aura role even when the
    # generic type snapshot still carries the ordinary creature face.
    aura = "enchantment" in cast.types and "aura" in cast.subtypes
    if not aura and item.context.get("cost_option") != BESTOW_CAST_OPTION_ID:
        return False
    return any(
        not isinstance(target, str) and target.controller == cast.controller and host._attachment_public_state(target)[2]
        for target in current_spell_target_subjects(host, item)
    )


def modified_aura_cast_runtime_dependencies(program, subscriptions):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    condition = program.event_condition
    if CAPABILITY not in program.capability_dependencies and not _uses_cast_condition_field(condition, FIELD):
        return ()
    if (subscriptions is not None or (program.event, program.active_zone) != ("spell.cast", "battlefield")
            or immutable_fingerprint(condition) != immutable_fingerprint(modified_aura_cast_condition())
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or "intervening_condition" in program.coverage
            or immutable_fingerprint(program.effects) != immutable_fingerprint((modified_aura_cast_effect(),))):
        raise SpellCastEventError("Modified Aura cast requires its original battlefield draw trigger")
    return DEPENDENCIES
