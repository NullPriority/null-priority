"""Prepare one physical departure batch and publish its completed facts."""
from __future__ import annotations
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from .composition_departure_commit import StickerSuccessor

from dataclasses import dataclass,replace

from .composition_batch_order_model import CompositionDepartureSubject,CompositionDepartureBatchRequest
from .composition_departure import CompositionZoneFact,CompositionZoneRole
from .errors import GameRuleError
from .discard_effect_origin import DiscardEffectOrigin
from .replacement.immutable import FrozenMap
from .zone_trigger_events import ZoneTransitionKind
from .composition_storage import PermanentCompositionStorage
from .zone_transition_model import ZoneMovePlan, ZoneDepartureSnapshot, capture_simultaneous_departure
from .composition_replacements import composition_component_destinations


@dataclass(frozen=True,slots=True)
class PreparedCompositionDepartureGroup:
    subject: CompositionDepartureSubject
    plan: ZoneMovePlan
    storage: PermanentCompositionStorage | None
    departure: ZoneDepartureSnapshot
    actor: str
    discard_effect_origin: DiscardEffectOrigin | None = None

    def __post_init__(self):
        if (not isinstance(self.subject,CompositionDepartureSubject) or not isinstance(self.plan,ZoneMovePlan)
                or not isinstance(self.departure,ZoneDepartureSnapshot)
                or self.storage is not None and not isinstance(self.storage,PermanentCompositionStorage)
                or type(self.actor) is not str or not self.actor
                or self.subject.card_state['object_id']!=self.plan.card.object_id
                or self.subject.requested_destination!=self.plan.requested_destination
                or self.subject.destination!=self.plan.destination
                or self.subject.transition_kind!=self.plan.prepared_replacement.transition_kind.value
                or self.plan.card.permanent_composition != self.storage
                or self.discard_effect_origin is not None and (
                    not isinstance(self.discard_effect_origin, DiscardEffectOrigin)
                    or self.subject.transition_kind != "discard"
                )):
            raise ValueError('Prepared physical group does not match its typed source and destination')


@dataclass(frozen=True,slots=True)
class PreparedCompositionDepartureBatch:
    request: CompositionDepartureBatchRequest
    groups: tuple[PreparedCompositionDepartureGroup,...]
    reason: str
    orders: tuple[tuple[str,...],...] | None=None

    sticker_successors: tuple[StickerSuccessor, ...] = ()

    def __post_init__(self):
        if (not isinstance(self.request,CompositionDepartureBatchRequest)
                or not isinstance(self.groups,tuple) or not self.groups
                or any(not isinstance(group,PreparedCompositionDepartureGroup) for group in self.groups)
                or tuple(group.subject for group in self.groups)!=self.request.subjects
                or type(self.reason) is not str or not self.reason):
            raise ValueError('A prepared physical batch requires its complete typed subjects')
        from .composition_departure_commit import StickerSuccessor
        if type(self.sticker_successors) is not tuple or any(
                type(row) is not StickerSuccessor for row in self.sticker_successors):
            raise GameRuleError("Expected typed sticker successor choices")
        if len({row.parent for row in self.sticker_successors}) != len(self.sticker_successors):
            raise GameRuleError("Duplicate sticker allocation")
        if self.orders is not None:self.request.ordered_ids(self.orders)

    @property
    def changes(self):
        return tuple((group.subject.card_state['object_id'],group.subject.requested_destination) for group in self.groups)

    def with_orders(self,orders):
        return replace(self,orders=tuple(tuple(order) for order in orders))

    def with_responses(self, responses):
        orders, picks = self.request.split_responses(responses)
        return self.with_orders(orders).with_sticker_successors(picks)

    def with_sticker_successors(self, selections):
        """Keep owner allocation independent of ordering and immutable across retries."""
        from .composition_departure_commit import _allocate_stickers, _physical_cards
        if self.sticker_successors:
            raise GameRuleError("Duplicate sticker allocation")
        selected = replace(self, sticker_successors=selections)
        remaining = {row.parent: row for row in selected.sticker_successors}
        for group in self.groups:
            if group.storage is None:
                continue
            root = group.plan.card
            selection = remaining.pop(root.logical_object_id, None)
            if selection is not None:
                _allocate_stickers(group, _physical_cards(root, group.storage), selection)
        if remaining:
            raise GameRuleError("Stale sticker allocation")
        return selected

    def validate_roots(self,owner):
        for group in self.groups:
            before=group.subject.card_state
            current=owner.state.cards.get(before['object_id'])
            if current is None or current is not group.plan.card:
                raise GameRuleError('The departure plan refers to a detached card')
            if (current.logical_object_id!=group.departure.logical_object_id
                    or current.ref != before["ref"] or current.oracle_id != before["oracle_id"]
                    or current.face_down is not before["face_down"]
                    or current.is_commander is not before["is_commander"]
                    or current.commander_designation_id != before.get("commander_designation_id")
                    or current.zone != before["zone"] or current.controller != before["controller"]
                    or current.owner!=before['owner'] or current.permanent_composition!=group.storage):
                raise GameRuleError('A prepared physical batch changed its current incarnation or physical store')


def prepare_command_return(owner, changes, snapshot):
    """Seal every targeted commander's direct departure before detaching any member."""
    from .commander_zones import capture_composed_commander_zone_components
    from .composition_storage import validate_composition_membership
    from .public_zone_moves import PublicZoneMoveSnapshot, target_player_commander_return_spec
    from .public_zone_moves_resolution import snapshot_public_zone_move_set
    from .semantic_runtime.zone_replacements import prepare_zone_change_replacement_batch

    if type(snapshot) is not PublicZoneMoveSnapshot or not snapshot.objects:
        raise GameRuleError("Direct command movement requires a nonempty commander snapshot")
    actor = snapshot.spec.target_seat
    if (actor not in owner.host.active_seats
            or snapshot.spec != replace(target_player_commander_return_spec(), target_seat=actor)
            or tuple(changes) != tuple((row.object_id, "command") for row in snapshot.objects)):
        raise GameRuleError("Direct command movement requires the exact targeted commander set")
    if snapshot != snapshot_public_zone_move_set(owner.host, actor=actor, spec=snapshot.spec):
        raise GameRuleError("The current commander set differs from the announced identities")
    try:
        validate_composition_membership(owner.state)
        designations = []
        for row in snapshot.objects:
            card = owner.state.cards.get(row.object_id)
            if (not row.matches_row(card) or row.controller != actor or card.zone != "battlefield"
                    or card.phased_out or card.is_commander is not True):
                raise GameRuleError("A commander left the targeted player's current battlefield")
            owner._preflight_departure(card)
            if card.permanent_composition is not None:
                parts = capture_composed_commander_zone_components(card)
                if not parts:
                    raise GameRuleError("A composed commander requires its designated physical cards")
                designations.extend(part.designation_id for part in parts)
            else:
                if not card.is_card_object or card.is_token:
                    raise GameRuleError("An ordinary commander must be a physical card")
                designations.append(card.commander_designation_id)
        if (any(type(value) is not str or not value for value in designations)
                or len(set(designations)) != len(designations)):
            raise GameRuleError("Every returning commander needs a unique designation")
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    prepared = prepare_zone_change_replacement_batch(owner.host, changes, error_type=GameRuleError)
    owner._validate_prepared_batch(changes, prepared)
    if any(plan.destination != "command" or plan.entry_prohibited or plan.event is None
           or plan.event.payload.get("destination") != "command" or plan.event.applied_effects or plan.counter_events
           or plan.transition_kind is not ZoneTransitionKind.ORDINARY
           or plan.state_revision != owner.state.revision for plan in prepared.values()):
        raise GameRuleError("The direct commander set cannot split or change destinations")
    return prepared


def prepare_composition_departure_batch(owner,changes,*,reason,transition_kinds=None,
        prepared_replacements=None,actor=None,position='top',replacement_selections=(),discard_effect_origin=None,
        ordered_sacrifice=False, command_return=None):
    """Read all destinations, physical stores and LKI before offering any order."""
    from .composition_departure_commit import _prepare
    from .composition_replacements import composition_ordering_principal
    from .model import CardInstance
    from .token_creation import token_copy_snapshot
    from .zone_trigger_processing import capture_departure_trigger_sources
    changes=tuple(changes);kinds=dict(transition_kinds or {});prepared=dict(prepared_replacements or {})
    if len({oid for oid,_ in changes})!=len(changes):raise GameRuleError('Physical batch subjects must be distinct')
    if prepared and set(prepared)!={oid for oid,_ in changes}:
        raise GameRuleError('Physical batch replacements do not cover every subject')
    direct = {}
    if command_return is not None:
        if (prepared_replacements is not None or kinds or actor is not None or position != "top"
                or replacement_selections or ordered_sacrifice or discard_effect_origin is not None):
            raise GameRuleError("A direct commander departure cannot use an external physical plan")
        prepared = prepare_command_return(owner, changes, command_return)
        actor = command_return.spec.target_seat
        direct = {row.object_id: row for row in command_return.objects}
    sources=capture_departure_trigger_sources(owner.host,semantic_events=True,origin='battlefield')
    groups=[]
    for object_id,destination in changes:
        root=owner.state.cards.get(object_id)
        kind = kinds.get(object_id, ZoneTransitionKind.ORDINARY)
        expected_zone = "hand" if kind is ZoneTransitionKind.DISCARD else "battlefield"
        if root is None or root.zone != expected_zone:
            raise GameRuleError("Physical batch departures must be in their original zones")
        current_actor=actor or root.controller
        owner.host._require_seat(current_actor,in_game=True)
        discard_origin = discard_effect_origin if kind is ZoneTransitionKind.DISCARD else None
        storage=root.permanent_composition
        if storage is not None:
            _root,_storage,plan=_prepare(owner,object_id,destination,storage.topology.physical_object_ids,
                None,current_actor,reason,position,replacement_selections,kind,prepared.get(object_id),
                command_member=direct.get(object_id))
        else:
            plan=owner._prepare_move(root,destination,controller=None,tapped=None,entry_pay_life=False,
                enter_face=None,battle_protector=None,aura_target_ref=None,resolving_as_aura_spell=False,
                aura_enchant_spec=None,position=position,reason=reason,log=False,
                replacement_selections=replacement_selections,prepared_replacement=prepared.get(object_id),
                transition_kind=kind, discard_effect_origin=discard_origin)
        if plan is None or isinstance(plan,CardInstance) or plan.destination=='battlefield' or plan.prepared_life_payment is not None:
            raise GameRuleError('Physical batch requires represented departures without entry or life-payment side effects')
        if direct and (not direct[object_id].matches_row(root) or plan.destination != "command"
                       or root.is_commander is not True or root.phased_out):
            raise GameRuleError("A direct command departure changed its subject or destination")
        chooser=composition_ordering_principal(owner.host,root,plan.prepared_replacement,current_actor)
        departure=capture_simultaneous_departure(owner.host, root, source_snapshot=sources)[1]
        if storage is not None:
            if departure.conditional_returns:
                raise GameRuleError('Linked composition departures require their represented group continuation')
            departure=replace(departure,copy_snapshot=token_copy_snapshot(owner.host,root))
        redirects,actors=composition_component_destinations(owner.host,root,plan.prepared_replacement,current_actor)
        subject=CompositionDepartureSubject(FrozenMap(root.to_dict()),destination,plan.destination,chooser,
            plan.library_position or 'top',kind.value,redirects,actors)
        groups.append(PreparedCompositionDepartureGroup(subject, plan, storage, departure, current_actor, discard_origin))
    request = CompositionDepartureBatchRequest(
        tuple(group.subject for group in groups), tuple(owner.host.apnap_order()),
        schema_version=2 if ordered_sacrifice else 1,
    )
    return PreparedCompositionDepartureBatch(request,tuple(groups),reason)


def _group_facts(owner,group,cards,departures,order,reason):
    from .composition_departure_commit import _parent_occurrence
    # CR 713.8e. A parent can only account for its complete physical group.
    expected = {state["object_id"] for state in group.subject.physical_states}
    if (cards.keys() != expected or departures.keys() != expected
            or len(order) != len(expected) or set(order) != expected
            or any(cards[key].object_id != key for key in expected)):
        raise GameRuleError("Incomplete or duplicate physical departure group")
    # Equal cardinalities alone cannot detect exchanged component snapshots
    # or a commander exception mistakenly applied to its sibling.
    incarnations = ({part.identity.object_id: part.identity.logical_object_id
                     for part in group.storage.parts} if group.storage is not None
                    else {group.plan.card.object_id: group.departure.logical_object_id})
    for key in order:
        destination = group.subject.component_destinations.get(key, group.plan.destination)
        if (departures[key].logical_object_id != incarnations.get(key)
                or cards[key] is not owner.state.cards.get(key)
                or cards[key].zone != destination):
            raise GameRuleError("Physical departure identity or destination mismatch")
    kind=ZoneTransitionKind(group.subject.transition_kind)
    if group.storage is None:
        card=group.plan.card
        return ((owner._zone_change_occurrence(card,departure=group.departure,destination=card.zone,
            reason=reason, transition_kind=kind, read_ahead_chapter=group.plan.prepared_replacement.read_ahead_chapter,
            discard_effect_origin=group.discard_effect_origin), card),)
    root=group.plan.card
    parent=replace(_parent_occurrence(root,group.departure,group.plan,len(cards),reason),transition_kind=kind)
    facts=[(parent,cards.get(root.object_id,root))]
    for object_id in order:
        card=cards[object_id]
        fact=owner._zone_change_occurrence(card,departure=departures[object_id],destination=card.zone,
            reason=reason,transition_kind=ZoneTransitionKind.ORDINARY,read_ahead_chapter=None)
        facts.append((replace(fact,composition=CompositionZoneFact(parent.composition.parent,
            CompositionZoneRole.COMPONENT,len(cards))),card))
    return tuple(facts)


def publish_composition_departure_batch(owner,batch,committed,counter_results,committed_counters=()):
    """Publish histories for every subject before discovering any batch trigger."""
    from .control_effects import synchronize_control_effects
    from .rules.city_blessing import synchronize_citys_blessing
    from .soulbond_state import end_pairs_containing,reconcile_soulbond_pairs
    from .zone_trigger_processing import dispatch_committed_discard_groups, record_zone_change_history, dispatch_zone_change_occurrence
    from .counter_placement_events import dispatch_counter_event_trees
    from .rules.state_triggers import observe_public_state_triggers
    from .rules.library_creature_arrival import dispatch_grouped_owned_land_arrivals
    from .trigger_processing import enqueue_trigger_batch
    if tuple(entry[0] for entry in committed) != batch.groups:
        raise GameRuleError("Physical departure groups differ from the prepared batch")
    synchronize_control_effects(owner.host,reason='physical departure batch committed')
    synchronize_citys_blessing(owner.host,reason='physical departure batch before trigger facts')
    end_pairs_containing(owner.host,(group.plan.card.object_id for group in batch.groups),reason='physical departure batch')
    reconcile_soulbond_pairs(owner.host)
    grouped_facts = tuple(
        (group.departure.trigger_sources, _group_facts(owner, group, cards, departures, order, batch.reason))
        for group, cards, departures, order in committed
    )
    for _sources, facts in grouped_facts:
        for fact, _card in facts:
            record_zone_change_history(owner.host, fact)
    triggers=[]
    for sources, facts in grouped_facts:
        physical_departures = tuple(fact for fact, _card in facts[1:])
        for index, (fact, card) in enumerate(facts):
            dispatch_zone_change_occurrence(
                owner.host, fact, card, departure_sources=sources.sources,
                departure_source_zones=sources.source_zones,
                departure_source_characteristics=sources.source_characteristics,
                trigger_batch=triggers, history_pre_recorded=True,
                composition_departures=physical_departures if index == 0 else (),
            )
    dispatch_committed_discard_groups(owner.host,
        (facts[0][0] for _sources, facts in grouped_facts), trigger_batch=triggers)
    for _sources, facts in grouped_facts:
        dispatch_committed_discard_groups(owner.host,
            (fact for fact, _card in facts[1:]), trigger_batch=triggers)
    dispatch_grouped_owned_land_arrivals(owner.host, (fact for _sources, facts in grouped_facts for fact, _card in facts),
                                          trigger_batch=triggers)
    dispatch_counter_event_trees(owner.host,tuple(counter_results),reason=batch.reason,trigger_batch=triggers,results=committed_counters)
    observe_public_state_triggers(owner.host,trigger_batch=triggers)
    enqueue_trigger_batch(owner.host,triggers)
    from .conditional_exile_return import return_from_departure_snapshots
    return_from_departure_snapshots(owner.host,tuple((group.plan.card,group.departure)
        for group in batch.groups if group.storage is None))
