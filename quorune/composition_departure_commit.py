from __future__ import annotations

"""Physical split coordination through the existing zone and object owners."""

from dataclasses import dataclass, replace
from .attachments import clear_object_attachment_relations
from .composition_departure import CompositionZoneFact,CompositionZoneRole
from .errors import GameRuleError,StateInvariantError
from .game_object_store import GameObjectStore
from .model import CardInstance
from .replacement.immutable import thaw_value
from .semantic_runtime import log_applied_zone_replacements
from .trigger_processing import enqueue_trigger_batch
from .zone_transition_model import ZoneDepartureSnapshot, ZoneMovePlan
from .zone_trigger_events import ZoneChangeOccurrence,ZoneTransitionKind,validate_zone_transition_request
from .zone_trigger_processing import dispatch_zone_change_occurrence,record_zone_change_history


def _prepare(owner,object_id,destination,order,chooser,actor,reason,position,selections,kind,prepared_replacement=None, *, command_member=None):
    root=validate_zone_transition_request(owner.state.cards,object_id,destination,kind)
    storage=root.permanent_composition
    if storage is None or len(storage.parts)<2:raise GameRuleError('A split requires a current stored composition')
    storage.validate_carrier(root)
    if (destination=='battlefield' or not isinstance(order,(list,tuple))
            or any(type(value) is not str for value in order)
            or len(order)!=len(set(order)) or set(order)!=set(storage.topology.physical_object_ids)):
        raise GameRuleError('A split requires the exact physical order and a departure destination')
    owner.host._require_seat(actor,in_game=True)
    if chooser is not None:owner.host._require_seat(chooser,in_game=True)
    direct = command_member is not None
    if direct:
        from .public_zone_moves import PublicZoneMoveObject
        if (type(command_member) is not PublicZoneMoveObject or not command_member.matches_row(root)
                or command_member.controller != actor or not storage.topology.commander_designation_ids
                or destination != "command" or kind is not ZoneTransitionKind.ORDINARY
                or prepared_replacement is None or prepared_replacement.destination != "command"
                or prepared_replacement.requested_destination != "command" or selections):
            raise GameRuleError("A command departure must retain the designated carrier and its direct move")
    elif storage.topology.commander_designation_ids and destination not in {'graveyard','exile','hand','library'}:
        raise GameRuleError('Composed commander destination choices require their represented group continuation')
    plan=owner._prepare_move(root,destination,controller=None,tapped=None,entry_pay_life=False,enter_face=None,
        battle_protector=None,aura_target_ref=None,resolving_as_aura_spell=False,aura_enchant_spec=None,
        position=position,reason=reason,log=False,replacement_selections=selections,
        prepared_replacement=prepared_replacement,transition_kind=kind)
    if isinstance(plan,CardInstance) or plan.destination=='battlefield':return root,storage,None
    if direct:
        if plan.requested_destination != "command" or plan.destination != "command":
            raise GameRuleError("A direct commander departure cannot become a replacement return")
    elif storage.topology.commander_designation_ids and plan.destination not in {'graveyard','exile','hand','library'}:
        raise GameRuleError('Composed commander destination choices require their represented group continuation')
    from .composition_replacements import composition_ordering_principal
    prepared=plan.prepared_replacement
    if chooser is not None and chooser != composition_ordering_principal(owner.host,root,prepared,actor):
        raise GameRuleError('The physical order belongs to a different principal')
    if plan.prepared_life_payment is not None:
        raise GameRuleError('Composition replacement side effects require their represented group continuation')
    return root,storage,plan


@dataclass(frozen=True, slots=True)
class StickerSuccessor:
    owner: str
    parent: str
    component: str

    def __post_init__(self):
        if any(type(value) is not str or not value for value in (self.owner, self.parent, self.component)):
            raise ValueError("Sticker allocation requires owner and both logical identities")


def _allocate_stickers(group, cards, selection):
    """Assign before reset, after redirects. Physical order never expresses a sticker choice."""
    from .rules.name_stickers import PLACEMENTS, placements
    from .zone_transition_model import PUBLIC_ZONES

    root = group.plan.card
    if (selection is None and PLACEMENTS not in root.annotations
            and PLACEMENTS not in group.subject.card_state.get("annotations", {})
            and all(PLACEMENTS not in card.annotations for card in cards.values())):
        return
    rows = placements(root)
    if rows != placements(CardInstance.from_dict(thaw_value(group.subject.card_state))):
        raise GameRuleError("The sticker ledger changed after departure preparation")
    for card in cards.values():
        if any(row not in rows for row in placements(card)):
            raise GameRuleError("Unpooled stickers on a stored component")
        card.annotations.pop(PLACEMENTS, None)
    public = [card for oid, card in cards.items()
              if group.subject.component_destinations.get(oid, group.plan.destination) in PUBLIC_ZONES]
    if not rows or not public:
        if selection is not None:
            raise GameRuleError("No public sticker allocation is available")
        return
    if selection is None and len(public) == 1:
        target = public[0]
    else:
        target = next((card for card in public if selection == StickerSuccessor(
            root.owner, root.logical_object_id, card.logical_object_id)), None)
        if target is None:
            raise GameRuleError("The owner must choose one current public sticker successor")
    target.annotations[PLACEMENTS] = [row.to_dict() for row in rows]


def _physical_cards(root,storage):
    result={}
    for snapshot,component in zip(storage.parts,storage.topology.components):
        card=snapshot.detached_card()
        card.zone='battlefield';card.controller=root.controller
        card.is_token=component.is_token;card.object_kind='token' if component.is_token else 'card'
        card.is_commander=component.commander_designation_id is not None
        card.commander_designation_id=component.commander_designation_id
        card.attachments=[];card.attached_to=None;card.attacking=None;card.blocking=None
        if card.is_token:card.annotations['copy_overrides']=thaw_value(snapshot.copiable_values)
        result[card.object_id]=card
    return result


def _component_move_plan(state, group, card) -> ZoneMovePlan:
    """The carrier's visibility and replacement destination can differ from each part's."""
    from .face_down_characteristics_model import reveals_face_down_departure

    destination = group.subject.component_destinations.get(card.object_id, group.plan.destination)
    return replace(group.plan, card=card, prepared_life_payment=None, enter_face=None,
        aura_entry_plan=None, prospective_battle_protector=None, manifest_entry=False,
        origin_identity_public=not card.face_down, destination=destination,
        library_position=group.subject.position if destination == "library" else None,
        reveal_face_down_departure=reveals_face_down_departure(state, card, destination))


def _physical_departure(snapshot,parent_departure):
    return ZoneDepartureSnapshot(origin='battlefield',controller=parent_departure.controller,
        logical_object_id=snapshot.identity.logical_object_id,characteristics={},attachments=(),attached_to=None,
        trigger_sources=parent_departure.trigger_sources,counters={} if parent_departure.counters is not None else None)


def _parent_occurrence(root,departure,plan,count,reason):
    return ZoneChangeOccurrence(object_id=root.object_id,card_ref=root.ref,owner=root.owner,
        origin='battlefield',destination=plan.destination,previous_controller=departure.controller,
        current_controller=root.owner,previous_logical_object_id=departure.logical_object_id,
        current_logical_object_id=f'{root.object_id}@{root.zone_change_counter+1}',
        zone_change_counter=root.zone_change_counter+1,token=root.is_token,card_object=root.is_card_object,
        previous_characteristics=departure.characteristics,current_characteristics={},
        previous_copy_snapshot=departure.copy_snapshot,previous_attachments=departure.attachments,
        previous_attached_to=departure.attached_to,previous_counters=departure.counters,
        current_counters={} if departure.counters is not None else None,
        schema_version=2 if departure.counters is not None else 1,cause=reason,
        transition_kind=plan.prepared_replacement.transition_kind,
        composition=CompositionZoneFact(plan.card.permanent_composition.topology.object_identity,
            CompositionZoneRole.PERMANENT,count))



def commit_prepared_composition_departures(owner,batch,*,damage_clears=(),simultaneous_life=None,
                                           sticker_successors=()):
    """Commit all prepared physical and ordinary arrivals before publication."""
    from .composition_departure_batch import PreparedCompositionDepartureBatch,publish_composition_departure_batch
    from .composition_replacements import project_composition_counters
    from .counter_placement import commit_counter_events_from_resolution
    from .entry_results import commit_prepared_entry_results
    from .zone_transition_journal import (
        finish_self_graveyard_shuffles, journal_self_graveyard_reveals, prepare_self_graveyard_reveals,
    )
    if not isinstance(batch,PreparedCompositionDepartureBatch):
        raise GameRuleError('Physical departure requires its typed prepared batch')
    from .semantic_runtime.zone_life_followup import (
        commit_zone_life_batches, publish_zone_life_records, validate_zone_life_batches,
    )

    order=batch.request.ordered_ids(batch.orders)
    if sticker_successors != () or type(sticker_successors) is not tuple:
        batch = batch.with_sticker_successors(sticker_successors)
    selections = {row.parent: row for row in batch.sticker_successors}
    with owner.host.transaction():
        batch.validate_roots(owner)
        from .composition_replacements import composition_component_destinations, composition_ordering_principal

        for group in batch.groups:
            root = group.plan.card
            result = group.plan.prepared_replacement
            subject = group.subject
            if group.storage is None:
                continue
            if result.state_revision != owner.state.revision or result.logical_object_id != root.logical_object_id:
                raise GameRuleError('The prepared composition replacement is stale')
            # A replacement source can change control independently of the departing object.
            principal = composition_ordering_principal(owner.host, root, result, group.actor)
            redirects, actors = composition_component_destinations(owner.host, root, result, group.actor)
            if (principal != subject.ordering_actor or redirects != subject.component_destinations
                    or actors != subject.component_ordering_actors or result.destination != subject.destination
                    or (group.plan.library_position or 'top') != subject.position):
                raise GameRuleError('The prepared component destinations or ordering principals changed')
        zone_plans = tuple(group.plan.prepared_replacement for group in batch.groups)
        validate_zone_life_batches(owner.host, zone_plans)
        if simultaneous_life is not None:
            from .life_change import validate_life_change_batch

            validate_life_change_batch(owner.host, simultaneous_life)
        if damage_clears:
            from .damage_results import clear_damage_for_permanents

            clear_damage_for_permanents(owner.host, damage_clears)
        groups=[]
        for group in batch.groups:
            captured=owner._capture_departure(group.plan.card,semantic_events=True)
            before=group.departure
            groups.append(replace(group,departure=replace(captured,trigger_sources=before.trigger_sources,
                characteristics=before.characteristics,counters=before.counters,attachments=before.attachments,
                attached_to=before.attached_to,copy_snapshot=before.copy_snapshot if group.storage is not None else captured.copy_snapshot)))
        batch=replace(batch,groups=tuple(groups))
        committed=[];physical={};plans={};departures={};composed=set()
        for group in batch.groups:
            root=group.plan.card
            if group.storage is None:
                cards={root.object_id:root};before={root.object_id:group.departure}
            else:
                cards=_physical_cards(root,group.storage)
                _allocate_stickers(group, cards, selections.pop(root.logical_object_id, None))
                snapshots={part.identity.object_id:part for part in group.storage.parts}
                before={oid:_physical_departure(snapshots[oid],group.departure) for oid in cards}
                composed.update(cards)
            members=tuple(oid for oid in order if oid in cards)
            committed.append((group,cards,before,members))
            physical.update(cards);departures.update(before)
            for oid in cards:
                plans[oid]=(_component_move_plan(owner.state, group, cards[oid])
                            if group.storage is not None else group.plan)
        if selections:
            raise GameRuleError("Stale sticker allocation")
        reveals = prepare_self_graveyard_reveals(
            owner.host, tuple(group.plan.prepared_replacement for group in batch.groups),
        )
        physical_reveals = {group.plan.card.object_id: tuple(cards.values())
                            for group, cards, _before, _members in committed if group.storage is not None}
        journal_self_graveyard_reveals(owner.host, reveals, physical_components=physical_reveals)
        owner.pin_characteristic_departures(tuple(group.plan.card for group in batch.groups))
        for group,_cards,_before,_members in committed:
            if group.storage is None:continue
            root=group.plan.card
            owner.host._remove_object_from_combat(root,reason='composed permanent left the battlefield')
            clear_object_attachment_relations(owner.state.cards,root,players=owner.state.players)
            owner.remove_from_zone(root)
        GameObjectStore(owner.host).commit(
            upserts=tuple(physical[oid] for oid in order if oid in composed),
            removals=tuple(group.plan.card.object_id for group in batch.groups if group.storage is not None))
        for oid in order:
            owner._commit_move(plans[oid],departures[oid],controller=None,tapped=None,enter_face=None,
                aura_target_ref=None,zone_timestamp=owner.next_timestamp(),reveal_to=(),already_detached=oid in composed)
            # This batch bypasses the ordinary single-move journal.
            from .zone_transition_journal import journal_face_down_departure
            journal_face_down_departure(owner.host, plans[oid])
        finish_self_graveyard_shuffles(owner, reveals, physical_components=physical_reveals)
        counter_results = []
        committed_counters = []
        for group,cards,_before,members in committed:
            if group.storage is not None:
                result=project_composition_counters(owner.host,group.plan.prepared_replacement,
                    tuple(cards[oid] for oid in members))
                placements = commit_counter_events_from_resolution(owner.host,result,reason=batch.reason,log=False,
                    error_type=GameRuleError,dispatch_events=False)
            else:
                result=group.plan.prepared_replacement
                placements = commit_prepared_entry_results(owner.host,result,group.plan.card,reason=batch.reason,
                    log=False,error_type=StateInvariantError)
            counter_results.append(result)
            committed_counters.extend(placements)
            log_applied_zone_replacements(owner.host,group.plan.prepared_replacement,group.plan.card,
                requested_destination=group.plan.requested_destination,error_type=StateInvariantError)
        if simultaneous_life is not None:
            from .life_change import commit_life_change_batch

            commit_life_change_batch(owner.host, simultaneous_life, dispatch_events=False)
        zone_life_records = commit_zone_life_batches(owner.host, zone_plans)
        publish_composition_departure_batch(owner, batch, tuple(committed), tuple(counter_results),
                                            tuple(committed_counters))
        if simultaneous_life is not None:
            from .player_result_events import dispatch_life_gain_records, dispatch_life_loss_records

            dispatch_life_loss_records(owner.host, simultaneous_life.records)
            dispatch_life_gain_records(owner.host, simultaneous_life.records)
        publish_zone_life_records(owner.host, zone_life_records)
        for group,cards,_before,_members in committed:
            if group.storage is not None:
                owner.host._log(group.actor,'composition.departure',f'{group.plan.card.ref} separated into its physical parts.',
                    {'object':group.plan.card.ref,'count':len(cards),'to':group.plan.destination,'reason':batch.reason},importance=1)
        return tuple(physical[oid] for oid in order)


def prepare_single_composition_batch(owner, object_id, destination, *, actor, reason, position,
                                     replacement_selections, transition_kind, prepared_replacement):
    """Resolve replacements once, retaining the single-move prevention result."""
    from .composition_departure_batch import prepare_composition_departure_batch

    root = owner.state.cards.get(object_id)
    if root is None or root.permanent_composition is None:
        raise GameRuleError('Composed departure source disappeared')
    _root, _storage, plan = _prepare(
        owner, object_id, destination, root.permanent_composition.topology.physical_object_ids,
        None, actor, reason, position, replacement_selections, transition_kind, prepared_replacement,
    )
    if plan is None:
        return None
    return prepare_composition_departure_batch(
        owner, ((object_id, destination),), reason=reason, actor=actor, position=position,
        transition_kinds={object_id: transition_kind},
        prepared_replacements={object_id: plan.prepared_replacement},
    )


def depart_composition(owner,object_id,destination,*,physical_order,chooser,actor,reason,
        position='top',replacement_selections=(),transition_kind=ZoneTransitionKind.ORDINARY,
        prepared_replacement=None,damage_clears=(),sticker_successor=None):
    """Adapt a single principal's physical order to the complete physical batch."""
    batch = prepare_single_composition_batch(
        owner, object_id, destination, actor=actor, reason=reason, position=position,
        replacement_selections=replacement_selections, transition_kind=transition_kind,
        prepared_replacement=prepared_replacement,
    )
    if batch is None:
        return ()
    principals = {key[0] for key, _refs in batch.request.choices}
    if type(chooser) is not str or (principals or {batch.groups[0].subject.ordering_actor}) != {chooser}:
        raise GameRuleError('The physical order belongs to a different principal')
    if not isinstance(physical_order,(list,tuple)) or any(type(oid) is not str for oid in physical_order):
        raise GameRuleError('A physical order must name each component')
    by_id={state['object_id']:state['ref'] for state in batch.groups[0].subject.physical_states}
    try:
        refs=tuple(by_id[oid] for oid in physical_order)
        if len(refs)!=len(by_id) or len(set(refs))!=len(refs):raise ValueError('Physical order must include every part once')
        orders=tuple(tuple(ref for ref in refs if ref in allowed) for _group,allowed in batch.request.choices)
        batch=batch.with_orders(orders)
    except (KeyError,ValueError) as exc:raise GameRuleError(str(exc)) from exc
    return commit_prepared_composition_departures(
        owner, batch, damage_clears=damage_clears,
        sticker_successors=() if sticker_successor is None else (sticker_successor,),
    )
