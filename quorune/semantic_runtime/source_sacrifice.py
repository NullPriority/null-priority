"""Bind the original source and delegate sacrifice to canonical zone movement."""
from ..attachment_references import AttachmentReferenceKind, SourceAttachmentSnapshot
from ..replacement.immutable import FrozenMap
from ..rules.committed_quantity_followups import CommittedQuantityFollowup
from ..rules.source_sacrifice_reflexive_search import FIELD, admitted_reflexive_sacrifice
from ..source_sacrifice_model import (
    CAST_PARTICIPANT_FIELD, ESCAPE_ENTRY_SACRIFICE_VERSION,
    FORMER_ATTACHMENT_SACRIFICE_VERSION, SOURCE_SACRIFICE_FIELD, UNATTACHMENT_SNAPSHOT,
    FixedSourceSacrificeIntent, fixed_source_sacrifice_dependencies,
    SACRIFICE_FREE_SUBSET_VERSION, SACRIFICE_TOKEN_VERSION, sacrifice_spirit_group,
)
from .context import SemanticNodeError
from .intents import IntentPlan, MoveObjectsSimultaneouslyIntent
from ..zone_trigger_events import ZoneTransitionKind


def lower_fixed_source_sacrifice(effect, context, *, handler_id):
    try:
        if not fixed_source_sacrifice_dependencies(effect, resolved=True):
            raise ValueError('Source sacrifice needs its explicit instruction version')
        if context.actor not in context.query.active_seats:
            raise ValueError('The resolving source-sacrifice controller is unavailable')
        source = context.source
        if source is None or not source.stack_ref:
            raise ValueError('Source sacrifice needs its resolving source frame')
        identity = (source.object_id, source.logical_object_id, source.card_ref)
        if effect[SOURCE_SACRIFICE_FIELD] == FORMER_ATTACHMENT_SACRIFICE_VERSION:
            snapshot = SourceAttachmentSnapshot.from_dict(effect[UNATTACHMENT_SNAPSHOT])
            former = snapshot.attached_object
            if (snapshot.relation is not AttachmentReferenceKind.EQUIPPED or former is None
                    or former.object_id == snapshot.source.object_id):
                raise ValueError('Unattachment sacrifice requires the exact former equipped permanent')
            if ((source.object_id is not None and source.object_id != snapshot.source.object_id)
                    or (source.logical_object_id is not None
                        and source.logical_object_id != snapshot.source.logical_object_id)):
                raise ValueError('Former attachment sacrifice requires its original Equipment frame')
            identity = (former.object_id, former.logical_object_id, former.reference)
        if all(value is None for value in identity):
            return IntentPlan(operation='self_zone_move', handler_id=handler_id,
                              intents=(), result_shape='by_player')
        participant = effect.get(CAST_PARTICIPANT_FIELD)
        if participant is not None:
            context.query.require_known_seat(participant)
        intent = FixedSourceSacrificeIntent(context.actor, source.stack_ref, *identity,
            context.default_reason, tuple(effect.get('_replacement_selections', ())), cast_participant=participant,
            reflexive_child=FrozenMap(effect[FIELD]) if FIELD in effect else None,
            escape_entry_guard=effect[SOURCE_SACRIFICE_FIELD] == ESCAPE_ENTRY_SACRIFICE_VERSION,
            unless_paid=effect.get("unless_paid"),
            free_subset=effect[SOURCE_SACRIFICE_FIELD] == SACRIFICE_FREE_SUBSET_VERSION,
            create_spirits=effect[SOURCE_SACRIFICE_FIELD] == SACRIFICE_TOKEN_VERSION)
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    return IntentPlan(operation='self_zone_move', handler_id=handler_id, intents=(intent,))


def _original_entry_exception(host, intent):
    from ..continuous_effect_model import ContinuousObjectIdentity
    from ..source_entry_cast_information import EntryCastInformation, SOURCE_ENTRY_CAST_INFORMATION_FIELD

    item = next((item for item in host.state.stack if item.ref == intent.source_stack_ref), None)
    if (item is None or item.kind != "triggered_ability" or item.controller != intent.actor
            or item.source_object_id != intent.object_id or item.context.get("event") != "permanent.enter"
            or item.context.get("card_object_identity") != intent.logical_object_id):
        raise SemanticNodeError("Escape sacrifice lost its exact original resolving entry")
    info = EntryCastInformation.from_dict(item.context.get(SOURCE_ENTRY_CAST_INFORMATION_FIELD))
    if info.source != ContinuousObjectIdentity(intent.object_id, intent.logical_object_id):
        raise SemanticNodeError("Escape sacrifice did not retain its original entering incarnation")
    if intent.unless_paid is not None:
        return info.was_paid_with(intent.unless_paid, source=ContinuousObjectIdentity(intent.object_id, intent.logical_object_id))
    return bool(info.cast and info.cast.escaped)


def _require_sacrifice_token_source(host, intent):
    from ..errors import GameRuleError
    from ..rules.source_sacrifice_shapes import fixed_source_sacrifice_runtime_dependencies
    from ..source_sacrifice_model import SACRIFICE_TOKEN_CAPABILITY
    from ..target_source import TARGETING_SOURCE_CONTEXT, TargetingSourceBinding

    item = next((row for row in host.state.stack if row.ref == intent.source_stack_ref), None)
    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != intent.actor or item.source_object_id != intent.object_id
            or item.context.get("currently_resolving") is not True or not item.semantic_key
            or item.context.get("event") != "permanent.graveyard"):
        raise GameRuleError("The sacrifice result lost its original resolving trigger")
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or SACRIFICE_TOKEN_CAPABILITY not in fixed_source_sacrifice_runtime_dependencies(program)):
        raise GameRuleError("The sacrifice result requires its registered creature-death source")
    if TARGETING_SOURCE_CONTEXT in item.context:
        original = TargetingSourceBinding.from_dict(item.context[TARGETING_SOURCE_CONTEXT])
        if original.object_id != intent.object_id or original.object_ref != intent.card_ref:
            raise GameRuleError("The source sacrifice lost its original permanent")
        return original.logical_object_id == intent.logical_object_id
    identity = item.context.get("source_logical_object_id")
    if not identity:
        raise GameRuleError("The source sacrifice requires an original incarnation")
    return identity == intent.logical_object_id


def apply_fixed_source_sacrifice(host, intent):
    if not isinstance(intent, FixedSourceSacrificeIntent):
        raise ValueError('Source sacrifice requires its immutable source intent')
    intent.__post_init__()
    if intent.free_subset:
        from ..discover_casting import require_subset_trigger

        trigger = next((row for row in host.state.stack if row.ref == intent.source_stack_ref), None)
        require_subset_trigger(host, trigger, intent.actor)
        if (trigger.source_object_id != intent.object_id or trigger.context["card"] != intent.card_ref
                or trigger.context["card_object_identity"] != intent.logical_object_id):
            return CommittedQuantityFollowup(())
    if intent.create_spirits and not _require_sacrifice_token_source(host, intent):
        return CommittedQuantityFollowup(())
    has_reward = intent.create_spirits or intent.free_subset
    card = host.state.cards.get(intent.object_id)
    if (card is None or card.ref != intent.card_ref
            or card.logical_object_id != intent.logical_object_id
            or card.zone != 'battlefield' or card.phased_out or card.controller != intent.actor):
        return CommittedQuantityFollowup(()) if has_reward or intent.cast_participant is not None else None
    if (intent.escape_entry_guard or intent.unless_paid is not None) and _original_entry_exception(host, intent):
        return None
    from .triggered_token_movement import capture_triggered_token_move_cause, denies_triggered_token_move

    item = next((value for value in host.state.stack if value.ref == intent.source_stack_ref), None)
    cause = capture_triggered_token_move_cause(host, item, intent.actor)
    if denies_triggered_token_move(host, card, "graveyard", ZoneTransitionKind.SACRIFICE, cause):
        return CommittedQuantityFollowup(()) if has_reward or intent.cast_participant is not None else None
    if has_reward:
        from ..sacrifice_prohibition_model import sacrifice_is_prohibited

        if sacrifice_is_prohibited(host.state, card):
            return CommittedQuantityFollowup(())
    reflexive = None
    if intent.reflexive_child is not None:
        from ..sacrifice_prohibition_model import sacrifice_is_prohibited

        if sacrifice_is_prohibited(host.state, card):
            return None
        reflexive = admitted_reflexive_sacrifice(host, intent)
    moved = host.move_objects_simultaneously_intent(MoveObjectsSimultaneouslyIntent(
        actor=intent.actor, object_refs=(card.ref,), expected_zones=('battlefield',),
        destination='graveyard', reason=intent.reason, transition_kind=ZoneTransitionKind.SACRIFICE,
        controlled_only=True, replacement_selections=intent.replacement_selections, triggered_movement_cause=cause))
    if has_reward:
        from ..rules.counted_sacrifice_tokens import committed_sacrifice_count

        # A replaced destination still pays the sacrifice. A different or unchanged
        # incarnation cannot contribute on a later trigger for the same death batch.
        if not committed_sacrifice_count(host, ((intent.object_id, intent.logical_object_id),)):
            return CommittedQuantityFollowup(())
        if intent.free_subset:
            from ..discover_casting import bind_sacrificed_subset

            return CommittedQuantityFollowup((FrozenMap(bind_sacrificed_subset(host, item, intent.actor)),))
        return CommittedQuantityFollowup((FrozenMap({**sacrifice_spirit_group(), "controller": intent.actor}),))
    if reflexive is not None:
        departed = host.state.cards.get(intent.object_id)
        if departed is None or (departed.zone != "battlefield" and departed.logical_object_id != intent.logical_object_id):
            from ..rules.reflexive_triggers import enqueue_resolving_reflexive

            parent, child = reflexive
            enqueue_resolving_reflexive(host, parent, child)
    if intent.cast_participant is None:
        return moved
    # CR 118.12 checks that the mandatory cost started, including a replaced destination.
    opponents = tuple(seat for seat in host.apnap_order() if seat != intent.cast_participant)
    if not opponents:
        return CommittedQuantityFollowup(())
    return CommittedQuantityFollowup((FrozenMap({
        'op': 'draw_each_player', 'players': opponents, 'count': 3, 'private': True,
    }),))
