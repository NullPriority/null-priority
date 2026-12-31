from __future__ import annotations

"""Project represented whole-object destination results onto physical parts."""

from dataclasses import replace
from .counter_permission import CounterPermissionSnapshot
from .errors import GameRuleError
from .replacement import AffectedObject
from .replacement.immutable import FrozenMap,thaw_value
from .replacement.operations import SetField, operation_to_dict
from .self_graveyard_exile_model import SELF_GRAVEYARD_SHUFFLE_RESULT, RevealForOwnerLibraryShuffle


def capture_composed_card_zone_components(card):
    from .composition_zone_replacement_model import CardZoneComponent
    storage=card.permanent_composition
    if storage is None or not card.is_token:return ()
    storage.validate_carrier(card)
    return tuple(CardZoneComponent(part.identity.object_id,part.identity.logical_object_id,part.card_state['ref'])
        for part,component in zip(storage.parts,storage.topology.components) if not component.is_token)


def composition_card_preparation(prepared):
    from .replacement.composition_scope import card_component_event
    try:event=card_component_event(prepared.event)
    except (ValueError,TypeError,KeyError) as exc:raise GameRuleError(str(exc)) from exc
    if event is None:return None
    return replace(prepared,event=event,destination=event.payload['destination'],counter_events=tuple(event.children))


def composition_component_destinations(host,root,prepared,actor):
    """Bind physical scope once for single and simultaneous preparation and commit."""
    from .commander_zones import capture_composed_commander_zone_components
    from .composition_commander_replacement_model import (
        EPOCH_FIELD, commander_component_destinations, payload_commander_components,
    )
    from .replacement.composition_scope import event_card_components

    if root.permanent_composition is not None:
        validate_composition_replacements(prepared)
    group = composition_card_preparation(prepared)
    try:
        payload = prepared.event.payload
        components = payload_commander_components(payload)
        if components != capture_composed_commander_zone_components(root):
            raise ValueError('Commander replacement snapshot does not match the current physical store')
        cards = event_card_components(prepared.event)
        if cards != capture_composed_card_zone_components(root):
            raise ValueError('Card-component replacement scope does not match the physical store')
        destinations = commander_component_destinations(payload)
        direct = bool(components) and prepared.requested_destination == "command"
        if direct:
            if (prepared.destination != "command" or destinations or prepared.event.applied_effects
                    or prepared.counter_events or payload.get(EPOCH_FIELD, 0) != 0):
                raise ValueError("A direct command departure cannot split the physical group")
        if components and group is not None:
            scoped = group.event.payload
            if (payload_commander_components(scoped) != components
                    or commander_component_destinations(scoped) != destinations):
                raise ValueError('Commander replacement differs between parent and card scope')
            # CR 903.9b choices are offered on the parent destination and epoch.
            # A separate hand/library transition would require a separate offer.
            if {prepared.destination, group.destination} & {'hand', 'library'} and (
                    group.destination != prepared.destination or scoped.get(EPOCH_FIELD) != payload.get(EPOCH_FIELD)):
                raise ValueError('Commander destination requires independent card-scope choices')
            if direct:
                # A token parent's card scope shares the base destination. Do not
                # turn non-designated cards into CR 903.9c commander exceptions.
                if group.destination != "command" or group.event.applied_effects or group.counter_events:
                    raise ValueError("A direct command arrival cannot split its card scope")
                return FrozenMap(), FrozenMap()
            if group.destination not in {'hand', 'library', 'graveyard', 'exile'}:
                raise ValueError('Unsupported commander card destination')
            if destinations and group.counter_events:
                raise ValueError('Counter riders on split commander destinations require per-destination preparation')
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if destinations and prepared.counter_events:
        raise GameRuleError('Counter riders on split commander destinations require per-destination preparation')
    actors = {}
    if group is not None:
        chooser = composition_ordering_principal(host, root, group, actor)
        for component in cards:
            # CR 903.9c exempts only designated cards selected by the owner.
            if component.object_id not in destinations:
                destinations[component.object_id] = group.destination
                actors[component.object_id] = chooser
    return FrozenMap(destinations),FrozenMap(actors)


def _composition_effects(prepared):
    effects = {effect.effect_id: effect for effect in prepared.effects}
    if len(effects) != len(prepared.effects):
        raise GameRuleError("Ambiguous composition replacement source")
    applied = prepared.event.applied_effects
    if len(set(applied)) != len(applied):
        raise GameRuleError("Repeated composition replacement application")
    if any(effect_id not in effects for effect_id in applied):
        raise GameRuleError('Applied composition replacement source is missing')
    if prepared.event.payload.get("destination") != prepared.destination:
        raise GameRuleError("Composition replacement destination differs from the resolved event")
    return effects


def validate_composition_replacements(prepared):
    """Keep unsupported child modifiers out of the physical commit boundary."""
    if prepared.keyword_grants or prepared.devour_sacrifices:
        raise GameRuleError('Composition entry riders require their represented group continuation')
    event=prepared.event
    if event is None:raise GameRuleError('Composition replacement event is missing')
    effects = _composition_effects(prepared)
    # CR 614.7. Available replacements are inert without a counter event.
    if prepared.counter_events and any(effect.event_kind=='counter.place' for effect in prepared.effects):
        raise GameRuleError('Per-part counter replacements require their represented group continuation')
    from .composition_commander_replacement_model import payload_commander_components, RETURNS_FIELD
    try:
        components = payload_commander_components(event.payload)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    applied_designations = set()
    for effect_id in event.applied_effects:
        effect=effects[effect_id]
        commander=next((row for row in components if effect.source_id==f'rule:903.9b:{row.designation_id}'),None)
        if commander is not None:
            applied_designations.add(commander.designation_id)
            operations=tuple(operation_to_dict(operation) for operation in effect.operations)
            if (effect.event_kind!='zone.change' or effect.optional is not True
                    or operations!=({'op':'union','field':RETURNS_FIELD,'values':[commander.designation_id]},)):
                raise GameRuleError('Commander component replacement operation is malformed')
            continue
        if effect.event_kind!='zone.change' or effect.optional:
            raise GameRuleError('Composition replacement result has an unsupported source')
        for operation in effect.operations:
            value=operation_to_dict(operation)
            if value.get('op')=='set' and value.get('field')=='destination':continue
            if value.get('op')=='create_affected_object_counter':continue
            if (isinstance(operation, RevealForOwnerLibraryShuffle)
                    and effect.operations == (SetField("destination", "library"), operation)
                    and thaw_value(event.payload.get(SELF_GRAVEYARD_SHUFFLE_RESULT)) == value):
                continue
            raise GameRuleError('Composition replacement operation is unrepresented')
    # Declines also consume the offer. Every actual return still needs a consumed offer.
    if components:
        from .composition_commander_replacement_model import validate_commander_component_returns
        try:
            selected = validate_commander_component_returns(event.payload, event.payload.get(RETURNS_FIELD, ()))
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        if not applied_designations.issuperset(selected):
            raise GameRuleError("Commander component return lacks an applied replacement")
    if tuple(event.children)!=tuple(prepared.counter_events):
        raise GameRuleError('Composition replacement children must be fixed counter leaves')
    for child in prepared.counter_events:
        if (child.kind!='counter.place' or child.children or child.applied_effects
                or child.affected_object is None or child.affected_object.object_id!=prepared.object_id
                or child.payload.get('follows_zone_destination') is not True
                or child.payload.get('target_zone')!=prepared.destination
                or type(child.payload.get('requested_amount')) is not int or child.payload['requested_amount']<1
                or type(child.payload.get('amount')) is not int
                or child.payload.get('amount')!=child.payload.get('requested_amount')
                or child.payload.get('_counter_prohibited') is True):
            raise GameRuleError('Composition counter result requires independent per-part preparation')
        permissions=child.payload.get('_counter_permissions')
        if permissions is not None and CounterPermissionSnapshot.from_dict(thaw_value(permissions)).rules:
            raise GameRuleError('Composition counter permissions require independent per-part preparation')
    group=composition_card_preparation(prepared)
    if group is not None:validate_composition_replacements(group)


def composition_ordering_principal(host,root,prepared,actor):
    if prepared.destination in ('graveyard','library','hand','command'):return root.owner
    chooser=actor
    if prepared.destination!='exile':return chooser
    by_id = _composition_effects(prepared)
    for effect_id in prepared.event.applied_effects:
        effect=by_id[effect_id]
        if any(operation_to_dict(operation)=={'op':'set','field':'destination','value':'exile'}
                for operation in effect.operations):
            sources=tuple(card for card in host.state.cards.values() if card.ref==effect.source_id)
            if len(sources)!=1 or sources[0].controller not in host.active_seats:
                raise GameRuleError('Composition exiling player is unavailable')
            chooser=sources[0].controller
    return chooser


def project_composition_counters(host,prepared,cards):
    """Build resolved counter leaves for each new physical incarnation."""
    validate_composition_replacements(prepared)
    from .replacement.composition_scope import event_card_components
    group=composition_card_preparation(prepared)
    card_ids={row.object_id for row in event_card_components(prepared.event)}
    events=[]
    for card in cards:
        scoped=group if group is not None and card.object_id in card_ids else prepared
        types=host._type_parts(str(host._effective_card_data(card).get('type_line') or ''))[0]
        for child in scoped.counter_events:
            payload=thaw_value(child.payload)
            payload.update(target_zone=card.zone,target_kind='card',target_types=sorted(types),
                target_controller=None,target_logical_object_id=card.logical_object_id)
            payload.pop('prospective_subject',None)
            events.append(replace(child,event_id=f'{child.event_id}:component:{card.logical_object_id}',
                affected_object=AffectedObject(card.object_id,card.owner,None),payload=payload))
    return replace(prepared,event=replace(prepared.event,children=tuple(events)),counter_events=tuple(events))
