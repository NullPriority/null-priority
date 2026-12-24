from __future__ import annotations

"""Canonical delegation of typed stack changes and trigger creation."""

from .intents import CounterStackIntent, CopyStackItemIntent, RetargetStackItemIntent
from ..errors import GameRuleError
from ..rules.departing_x_reflexive import PaidDepartureDamageIntent, queue_paid_damage
from ..replacement.immutable import thaw_value
from ..rules.qualified_library_cast import ResolveQualifiedLibraryCastIntent
from ..reflexive_trigger_model import CollectEvidenceIntent, QueueReflexiveTriggerIntent, QueueRevealUntilReflexiveIntent


STACK_INTENT_TYPES = (CollectEvidenceIntent, CounterStackIntent, CopyStackItemIntent, RetargetStackItemIntent,
                      QueueReflexiveTriggerIntent, QueueRevealUntilReflexiveIntent, ResolveQualifiedLibraryCastIntent, PaidDepartureDamageIntent)


def execute_stack_counter(host, intent: CounterStackIntent) -> None:
    if not any(item.ref == intent.stack_ref for item in host.state.stack):
        return
    if intent.activation_prohibition is not None:
        from ..stack_counter import counter_ability_with_activation_lock

        prohibition = intent.activation_prohibition
        counter_ability_with_activation_lock(
            host, intent.stack_ref, source=prohibition.source,
            actor=intent.actor, reason=intent.reason, mode=prohibition.mode,
        )
        return
    if intent.ability_source_loss is not None:
        from ..stack_counter import counter_ability_with_source_loss

        counter_ability_with_source_loss(
            host, intent.stack_ref, source=intent.ability_source_loss,
            actor=intent.actor, reason=intent.reason,
        )
        return
    if intent.ability_source_destroy is not None:
        from ..stack_counter import counter_ability_with_source_destroy

        counter_ability_with_source_destroy(
            host, intent.stack_ref, source=intent.ability_source_destroy,
            actor=intent.actor, reason=intent.reason,
            replacement_selections=intent.replacement_selections,
        )
        return
    if intent.counter_destination is not None:
        from ..stack_counter import counter_stack_item
        from ..zone_trigger_events import COUNTER_SPELLJACK_DESTINATION, COUNTER_SUSPEND_DESTINATION

        if intent.counter_destination == COUNTER_SUSPEND_DESTINATION:
            from ..effect_runtime.cast_spell_suspend import apply_counter_spell_suspend

            apply_counter_spell_suspend(host, intent)
            return
        if intent.counter_destination == COUNTER_SPELLJACK_DESTINATION:
            from ..rules.counter_spelljack import apply_counter_spelljack

            apply_counter_spelljack(host, intent)
            return
        counter_stack_item(
            host, intent.stack_ref, reason=intent.reason, countered_by=intent.countered_by,
            source_controller=intent.source_controller,
            counter_destination=intent.counter_destination, replacement_selections=intent.replacement_selections,
        )
        return
    host._counter_stack_item(
        intent.stack_ref, reason=intent.reason, countered_by=intent.countered_by,
        source_controller=intent.source_controller,
    )


def execute_stack_copy(host, intent: CopyStackItemIntent) -> str | None:
    from ..rules.event_spell_copy import resolve_event_spell_copy_source
    from ..rules.exile_spell_copy_grant import resolving_exile_spell_copy_grant

    bound = resolve_event_spell_copy_source(
        host, {"stack": intent.target_stack_ref, "copy_source": intent.copy_source},
    ) if intent.copy_source is not None else None
    target = bound.item() if bound is not None else next(
        (item for item in host.state.stack if item.ref == intent.target_stack_ref), None,
    )
    if target is None:
        raise GameRuleError("The stack object selected for copying no longer exists")
    from ..rules.announced_ability_copies import copy_prohibited

    if copy_prohibited(host, target):
        return None
    characteristics = thaw_value(bound.characteristics) if bound is not None else None
    if intent.permanent_copy is not None and intent.permanent_copy.kind != "exile_cast_grant":
        from ..rules.stack_spell_copy_shapes import apply_permanent_spell_copy_exception

        if characteristics is None:
            original = host.state.cards.get(target.card_object_id or "")
            if original is None:
                raise GameRuleError("Permanent spell copy lost its original card or snapshot")
            characteristics = host._spell_copy_characteristics(original)
        try:
            characteristics = apply_permanent_spell_copy_exception(intent.permanent_copy, characteristics)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    with resolving_exile_spell_copy_grant(host, intent, bound):
        copied = host._copy_stack_item(
            controller=intent.controller,
            target=target,
            targets=list(intent.targets),
            target_groups=thaw_value(intent.target_groups),
            reason=intent.reason,
            target_snapshots=thaw_value(intent.target_snapshots) if intent.target_snapshots is not None else None,
            copiable_characteristics=characteristics,
        )
    return copied.ref


def execute_stack_intent(sink, intent):
    if isinstance(intent, CollectEvidenceIntent):
        from ..semantic_choices.memory_evidence import pay_and_queue
        return intent.actor, pay_and_queue(sink, intent)
    if isinstance(intent, ResolveQualifiedLibraryCastIntent):
        from ..rules.qualified_library_cast import execute_qualified_library_cast
        return intent.actor, execute_qualified_library_cast(sink, intent)
    if isinstance(intent, PaidDepartureDamageIntent):
        return intent.controller, queue_paid_damage(sink, intent)
    if isinstance(intent, QueueRevealUntilReflexiveIntent):
        from ..rules.reveal_until_reflexive import enqueue_reveal_until_reflexive
        return intent.controller, enqueue_reveal_until_reflexive(sink, intent)
    if isinstance(intent, QueueReflexiveTriggerIntent):
        from ..rules.reflexive_triggers import enqueue_reflexive_trigger
        return intent.controller, enqueue_reflexive_trigger(sink, intent)
    if isinstance(intent, CounterStackIntent):
        sink.counter_stack_intent(intent)
        return intent.stack_ref, None
    if isinstance(intent, CopyStackItemIntent):
        return intent.target_stack_ref, sink.copy_stack_item_intent(intent)
    if isinstance(intent, RetargetStackItemIntent):
        return intent.target_stack_ref, sink.retarget_stack_item_intent(intent)
    raise TypeError('Unknown typed stack intent')
