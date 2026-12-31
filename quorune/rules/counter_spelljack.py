"""Fixed spell counter that exiles the countered card with persistent free play."""

from __future__ import annotations

from ..errors import GameRuleError
from ..impulse_access_model import ImpulseAccessDuration
from ..zone_trigger_events import (
    COUNTER_DESTINATION_CAPABILITY,
    COUNTER_DESTINATION_FIELD,
    COUNTER_SPELLJACK_DESTINATION,
)
from .spell_closure_common import (
    counter_spell_destination_dependencies,
    fixed_any_spell_target_schema,
    single_direct_spell_dependencies,
)

COUNTER_SPELLJACK_REQUIRED = (
    COUNTER_DESTINATION_CAPABILITY,
    "stack.counter.effect",
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
    "casting.permission.one_shot_exile_without_mana",
    "casting.lifecycle.fixed_zone_cast",
)


def counter_spelljack_effect():
    return {
        "op": "counter_stack_target",
        "stack": "$target.0",
        COUNTER_DESTINATION_FIELD: COUNTER_SPELLJACK_DESTINATION,
    }


def counter_spelljack_target_schema():
    return fixed_any_spell_target_schema()


def counter_spelljack_node_capabilities(effect, target_schema):
    return counter_spell_destination_dependencies(
        effect,
        target_schema,
        destination=COUNTER_SPELLJACK_DESTINATION,
        capabilities=COUNTER_SPELLJACK_REQUIRED,
        error_message="Spelljack requires the complete fixed any-spell counter",
    )


def counter_spelljack_runtime_dependencies(program):
    return single_direct_spell_dependencies(
        program,
        matches=lambda effect: effect.get(COUNTER_DESTINATION_FIELD) == COUNTER_SPELLJACK_DESTINATION,
        dependencies=counter_spelljack_node_capabilities,
        error_message="Counter exile free-play requires its original spell resolution",
    )


def _spelljack_source(host, actor, target):
    resolving = tuple(
        item for item in host.state.stack if item.context.get("currently_resolving") is True
    )
    if len(resolving) != 1:
        raise GameRuleError("Spelljack requires one live resolving spell")
    source, = resolving
    if (
        source.kind not in {"spell", "spell_copy"}
        or source.controller != actor
        or source.targets != [target.ref]
        or not source.semantic_key
    ):
        raise GameRuleError("Spelljack lost its original legal spell target")
    program = host.semantics.get(source.semantic_key)
    if program is None or not host.semantic_program_is_current_trusted(program):
        raise GameRuleError("Spelljack has no current trusted spell program")
    try:
        required = counter_spelljack_runtime_dependencies(program)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if not required or not set(required) <= set(program.capability_dependencies):
        raise GameRuleError("Spelljack lost its original effect authority")
    return source


def apply_counter_spelljack(host, intent):
    from ..stack_counter import counter_stack_item

    target = next((item for item in host.state.stack if item.ref == intent.stack_ref), None)
    if target is None:
        return
    source = _spelljack_source(host, intent.actor, target)
    original = host.state.cards.get(target.card_object_id or "")
    physical = original is not None and original.zone == "stack" and original.object_kind == "card"
    with host.transaction():
        counter_stack_item(
            host,
            target.ref,
            reason=intent.reason,
            countered_by=intent.countered_by,
            source_controller=intent.source_controller,
            counter_destination="exile",
            replacement_selections=intent.replacement_selections,
        )
        exiled = host.state.cards.get(target.card_object_id or "") if physical else None
        if exiled is None or exiled.zone != "exile" or exiled.face_down or not exiled.is_card_object:
            return
        exiled.annotations["temporary_play_permission"] = {
            "player": intent.actor,
            "zone": "exile",
            "allow_land": True,
            "allow_spell": True,
            "without_mana_cost": True,
            "duration": ImpulseAccessDuration.UNTIL_USED.value,
            "not_before_turn_sequence": host.state.turn_sequence,
            "linked_play_incarnation": exiled.logical_object_id,
            "source": source.ref,
        }
        host._log(
            intent.actor,
            "permission.play",
            f"{intent.actor} may play {exiled.ref} without paying its mana cost while exiled.",
            {
                "player": intent.actor,
                "object": exiled.ref,
                "zone": exiled.zone,
                "without_mana_cost": True,
                "duration": ImpulseAccessDuration.UNTIL_USED.value,
                "reason": intent.reason,
            },
            importance=2,
            changed_objects=[exiled.object_id],
            changed_players=[intent.actor],
        )
