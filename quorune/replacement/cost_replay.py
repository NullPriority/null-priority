from __future__ import annotations

"""Validate recorded priority-action costs against their original payment choices."""

from typing import Any, Mapping

from ..additional_cost_vocabulary import BLIGHT_CAST_PAYMENT_FIELD, FIXED_ZONE_CHANGE_COST_CONTRACTS
from ..rules.activation_zone_change_costs import activation_zone_change_cost_reference
from .model import ReplaceableEvent, ReplacementEffect, ReplacementEffectError, ReplacementEventBatch


def _zone_cost_affected_object_matches(
    event: ReplaceableEvent,
    *,
    seat: str,
    origin: object,
) -> bool:
    affected = event.affected_object
    return bool(
        affected is not None
        and (
            (origin == "battlefield" and affected.controller == seat)
            or (origin != "battlefield" and affected.owner == seat)
        )
    )


def _activation_zone_cost_event_is_valid(
    event: ReplaceableEvent,
    response: Mapping[str, Any],
    *,
    seat: str,
) -> bool:
    payload = event.payload
    origin = payload.get("origin")
    destination = payload.get("destination")
    cost_ref = activation_zone_change_cost_reference(
        response,
        origin=origin,
        destination=destination,
        object_ref=payload.get("object_ref"),
    )
    return bool(
        cost_ref
        and _zone_cost_affected_object_matches(event, seat=seat, origin=origin)
        and event.event_id.startswith("zone.change:")
        and event.event_id.endswith(f":{cost_ref}")
    )


def _casting_zone_cost_selected_refs(response, *, origin, destination, object_ref):
    matching_fields = {
        choice_field
        for contract_origin, contract_destination, choice_field in (
            FIXED_ZONE_CHANGE_COST_CONTRACTS.values()
        )
        if origin == contract_origin and destination == contract_destination
    }
    if not matching_fields:
        return ()
    raw_refs = None
    for field in sorted(matching_fields):
        if response.get(field) is not None:
            raw_refs = response[field]
            break
    if raw_refs is None:
        from ..rules.random_discard_additional_cost import random_spell_cost_reference
        ref=random_spell_cost_reference(response,origin=origin,destination=destination,object_ref=object_ref)
        if ref is not None:raw_refs=(ref,)
    # Historical fixed-sacrifice continuations used cost_cards before the
    # typed zone-change cost vocabulary was introduced.
    if (
        raw_refs is None
        and origin == "battlefield"
        and destination == "graveyard"
    ):
        raw_refs = response.get("cost_cards")
    selected_refs = (
        tuple(raw_refs)
        if isinstance(raw_refs, (list, tuple))
        and raw_refs
        and all(type(value) is str for value in raw_refs)
        and len(set(raw_refs)) == len(raw_refs)
        else ()
    )
    return selected_refs


def _casting_zone_cost_event_is_valid(
    event: ReplaceableEvent,
    response: Mapping[str, Any],
    *,
    seat: str,
) -> bool:
    payload = event.payload
    origin = payload.get("origin")
    destination = payload.get("destination")
    selected_refs = _casting_zone_cost_selected_refs(
        response, origin=origin, destination=destination, object_ref=payload.get("object_ref"),
    )
    return bool(
        selected_refs
        and payload.get("object_ref") in selected_refs
        and _zone_cost_affected_object_matches(event, seat=seat, origin=origin)
        and event.event_id.startswith("zone.change:")
        and event.event_id.endswith(f":{payload.get('object_ref')}")
    )


def _activation_batch_cost_refs(response:Mapping[str,Any]) -> tuple[str,...] | None:
    from ..rules.activation_zone_change_costs import selected_activation_zone_cost_count

    summary=response.get('cost_summary')
    if not isinstance(summary,Mapping):return None
    if "mill_library" in summary:
        from ..rules.activation.mill_library_cost import mill_cost_continuation

        refs=response.get("_mill_library_cost_refs")
        count=len(refs) if mill_cost_continuation(response) and isinstance(refs, (list, tuple)) else None
    elif 'random_discard' in summary:
        refs=response.get('_random_discard_cost_refs')
        count=summary['random_discard']
        count = count if type(count) is int and 1 <= count <= 4 else None
    else:
        refs=response.get('cost_objects') or response.get('cost_cards')
        choices=summary.get('choose_cost')
        if not isinstance(choices,(list,tuple)) or len(choices)!=1 or not isinstance(choices[0],Mapping):return None
        from ..rules.activation_zone_change_costs import ANNOUNCED_ZONE_COST_ORIGINS, announced_zone_cost_replay_refs
        if choices[0].get('k') in ANNOUNCED_ZONE_COST_ORIGINS:
            resolved = announced_zone_cost_replay_refs(choices[0], response)
            return resolved if resolved and len(resolved) > 1 else None
        count = selected_activation_zone_cost_count(response, choices[0])
    if (count is None or not isinstance(refs,(list,tuple)) or len(refs) < 2
            or count!=len(refs) or any(type(ref) is not str or not ref for ref in refs)
            or len(set(refs))!=len(refs)):
        return None
    return tuple(refs)


def _selected_zone_result_payment_ids(batch, response, *, action):
    from ..semantic_runtime.graveyard_exile import direct_token_event_id, direct_token_is_pending
    from ..semantic_runtime.zone_life_followup import zone_result_event_ref, zone_life_is_pending

    if direct_token_is_pending(batch):
        event_id = direct_token_event_id(batch)
    elif zone_life_is_pending(batch):
        event, = batch.events
        if not isinstance(event.payload.get("source"), str) or not event.payload["source"]:
            raise ReplacementEffectError("Selected zone life lost its source")
        event_id = event.event_id
    else:
        return ()
    if action not in {"cast", "activate"}:
        raise ReplacementEffectError("Selected zone result requires a resumable paid departure")
    ref = zone_result_event_ref(event_id)
    if action == "cast":
        refs = _casting_zone_cost_selected_refs(response, origin="battlefield", destination="graveyard", object_ref=ref)
    else:
        selected = activation_zone_change_cost_reference(
            response, origin="battlefield", destination="graveyard", object_ref=ref,
        )
        refs = _activation_batch_cost_refs(response) or ((selected,) if selected else ())
    if ref not in refs:
        raise ReplacementEffectError("Selected zone result no longer belongs to an announced death cost")
    journal = response.get("_mana_replacement_selections") or {}
    if not isinstance(journal, Mapping):
        raise ReplacementEffectError("Selected zone life payment journal is malformed")
    linked_ids = {
        key for key in journal if zone_result_event_ref(key) in refs
        or type(key) is str and key.startswith("zone.change:") and any(key.endswith(":" + candidate) for candidate in refs)
    }
    return {event_id, *linked_ids}


def _counter_cost_event_matches(
    batch: ReplacementEventBatch,
    effects: tuple[ReplacementEffect, ...],
    response: Mapping[str, Any],
    *,
    seat: str,
    action: str,
) -> bool:
    event, = batch.events
    payload = event.payload
    common_valid = (
        payload.get("placing_player") == seat
        and payload.get("target_kind") == "permanent"
        and type(payload.get("counter_name")) is str
        and bool(payload.get("counter_name"))
        and type(payload.get("amount")) is int
        and payload.get("amount", 0) > 0
    )
    if action == "turn_face_up":
        payment_id = response.get("_mana_payment_id")
        card_ref = response.get("card")
        action_valid = bool(
            payload.get("effect_generated") is True
            and payload.get("counter_name") == "+1/+1"
            and payload.get("amount") == 1
            and payload.get("target_zone") == "battlefield"
            and type(payment_id) is str
            and payment_id
            and type(card_ref) is str
            and card_ref
            and event.event_id
            == f"counter.place:{payment_id}:{card_ref}:megamorph"
            and payload.get("source") == card_ref
        )
    elif action == "suspend":
        payment_id = response.get("_mana_payment_id")
        card_ref = response.get("card")
        action_valid = bool(
            payload.get("effect_generated") is True
            and payload.get("counter_name") == "time"
            and payload.get("target_zone") == "exile"
            and type(payment_id) is str
            and payment_id
            and type(card_ref) is str
            and card_ref
            and event.event_id
            == f"counter.place:{payment_id}:{card_ref}:suspend"
            and payload.get("source") == card_ref
        )
    elif action == "activate":
        common_valid = common_valid and (
            payload.get("effect_generated") is False
        )
        from ..rules.selected_counter_costs import (
            blight_activation_cost_event_is_valid, is_blight_activation_cost_event,
        )
        from ..rules.activation.counter_costs import (
            is_source_counter_placement_event, source_counter_placement_event_is_valid,
        )

        if is_blight_activation_cost_event(event, response):
            action_valid = blight_activation_cost_event_is_valid(batch, effects, response, seat=seat)
        elif is_source_counter_placement_event(event, response):
            action_valid = source_counter_placement_event_is_valid(batch, effects, response, seat=seat)
        else:
            action_valid = payload.get("counter_name") == "loyalty"
    elif action == "cast" and BLIGHT_CAST_PAYMENT_FIELD in response:
        from ..rules.casting.blight_costs import blight_cast_cost_event_matches

        common_valid = common_valid and payload.get("effect_generated") is False
        action_valid = blight_cast_cost_event_matches(batch, effects, response, seat=seat)
    else:
        common_valid = common_valid and (
            payload.get("effect_generated") is False
        )
        payment_id = response.get("_mana_payment_id")
        card_ref = response.get("card")
        prefix = f"counter.cost:{payment_id}:{card_ref}:additional:"
        suffix = event.event_id.removeprefix(prefix)
        action_valid = bool(
            type(payment_id) is str
            and payment_id
            and type(card_ref) is str
            and card_ref
            and event.event_id.startswith(prefix)
            and suffix.isdecimal()
            and str(int(suffix)) == suffix
            and payload.get("source") == card_ref
        )
    return common_valid and action_valid


def _priority_action_cost_event_ids(
    batch: ReplacementEventBatch,
    effects: tuple[ReplacementEffect, ...],
    *,
    action: str,
    response: Mapping[str, Any],
    seat: str,
) -> set[str]:
    from ..rules.mana_life_result import mana_life_replacement_event
    from ..rules.casting.whole_zone_cost_frame import WHOLE_ZONE_COST_FRAME_FIELD, whole_zone_cost_event_ids

    from ..rules.mana_point_result import mana_counter_replacement_event

    mana_result = mana_life_replacement_event(batch, response, seat) or mana_counter_replacement_event(batch, response, seat)
    if mana_result is not None:
        return {mana_result.event_id}
    if action == "combat_block_payment":
        from ..rules.opponent_block_control import block_payment_cost_event_ids

        return block_payment_cost_event_ids(batch, response, seat)
    from ..semantic_runtime.graveyard_exile import direct_token_is_pending

    if WHOLE_ZONE_COST_FRAME_FIELD in response and direct_token_is_pending(batch):
        return whole_zone_cost_event_ids(batch, response, action=action, seat=seat)
    if result_ids := _selected_zone_result_payment_ids(batch, response, action=action):
        return result_ids
    if WHOLE_ZONE_COST_FRAME_FIELD in response:
        return whole_zone_cost_event_ids(batch, response, action=action, seat=seat)
    if action == 'activate' and len(batch.events) > 1:
        refs=_activation_batch_cost_refs(response)
        if (
            refs is None or len(batch.events) != len(refs)
            or {event.payload.get('object_ref') for event in batch.events} != set(refs)
            or len({event.event_id for event in batch.events}) != len(refs)
            or any(event.kind != 'zone.change' or not _counted_activation_cost_event_is_valid(
                event, response, seat=seat,
            ) for event in batch.events)
        ):
            raise ReplacementEffectError('Counted activation cost continuation is malformed')
        return {event.event_id for event in batch.events}
    if action not in {
        "cast",
        "activate",
        "turn_face_up",
        "suspend",
        "stage_cast_lifecycle", "companion_to_hand",
    } or len(batch.events) != 1:
        raise ReplacementEffectError(
            "Priority-action cost continuation is malformed"
        )
    event = batch.events[0]
    payload = event.payload
    common_valid = False
    action_valid = False
    if event.kind == "mill.amount" and action == "activate":
        from ..rules.activation.mill_library_cost import mill_cost_amount_event_matches

        common_valid = action_valid = mill_cost_amount_event_matches(event, response, seat)
    elif event.kind == "counter.place":
        common_valid = action_valid = _counter_cost_event_matches(
            batch, effects, response, seat=seat, action=action,
        )
    elif event.kind == "zone.change":
        if action == 'companion_to_hand':
            affected=event.affected_object;card_ref=response.get('card')
            common_valid=action_valid=bool(affected is not None and affected.owner==seat
                and payload.get('origin')=='outside' and payload.get('destination')=='hand'
                and payload.get('object_ref')==card_ref and type(card_ref) is str and bool(card_ref)
                and event.event_id.startswith('zone.change:') and event.event_id.endswith(':'+card_ref))
        elif action in {"suspend", "stage_cast_lifecycle"}:
            affected = event.affected_object
            card_ref = response.get("card")
            common_valid = action_valid = bool(
                affected is not None
                and affected.owner == seat
                and payload.get("origin") == "hand"
                and payload.get("destination") == "exile"
                and payload.get("object_ref") == card_ref
                and type(card_ref) is str
                and bool(card_ref)
                and event.event_id.startswith("zone.change:")
                and event.event_id.endswith(f":{card_ref}")
            )
        else:
            common_valid = action_valid = (
                _activation_zone_cost_event_is_valid(event, response, seat=seat)
                if action == "activate"
                else _casting_zone_cost_event_is_valid(event, response, seat=seat)
            )
    if not common_valid or not action_valid:
        raise ReplacementEffectError(
            "Priority-action cost continuation event is malformed"
        )
    return {event.event_id}


def _selected_zone_cost_journal_ids(journal, event, refs):
    """Keep only the current payment and valid earlier journal entries."""
    current=event.event_id[:-len(':'+event.payload['object_ref'])].split(':')
    if len(current)!=3 or any(not n.isdecimal() for n in current[1:]):raise ReplacementEffectError('Current counted casting event identity is malformed')
    boundary=tuple(map(int,current[1:]))
    from ..semantic_runtime.zone_life_followup import zone_result_event_ref

    ids=set();seen=set()
    for event_id in journal:
        followup = zone_result_event_ref(event_id)
        if followup is not None:
            if followup not in refs or followup == event.payload["object_ref"]:
                raise ReplacementEffectError("Zone followup does not belong to an earlier payment")
            ids.add(event_id)
            continue
        if type(event_id) is not str:raise ReplacementEffectError('Counted casting replacement journal is malformed')
        matches=[ref for ref in refs if event_id.endswith(':'+ref)]
        if len(matches)!=1:raise ReplacementEffectError('Counted casting replacement journal names an unselected object')
        ref=matches[0];prefix=event_id[:-len(':'+ref)].split(':')
        if len(prefix)!=3 or prefix[0]!='zone.change' or any(not n.isdecimal() for n in prefix[1:]) or ref in seen:
            raise ReplacementEffectError('Counted casting replacement journal identity is malformed')
        recorded=tuple(map(int,prefix[1:]))
        if event_id!=event.event_id and (ref==event.payload['object_ref'] or recorded[0]>boundary[0] or recorded[1]>=boundary[1]):
            raise ReplacementEffectError('Counted casting replacement journal is not prior to the pending object')
        seen.add(ref);ids.add(event_id)
    return ids


def _prior_casting_zone_cost_event_ids(batch, response, *, seat):
    """Retain selected-object choices across a rolled-back multi-cost cast."""
    from ..rules.casting.ordered_zone_cost_frame import ORDERED_ZONE_COST_FRAME_FIELD, OrderedZoneCostFrame

    journal = response.get("_mana_replacement_selections")
    if ORDERED_ZONE_COST_FRAME_FIELD in response:
        frame = OrderedZoneCostFrame.from_dict(response[ORDERED_ZONE_COST_FRAME_FIELD])
        frame.validate_response(response)
        if len(batch.events) != 1 or not _casting_zone_cost_event_is_valid(batch.events[0], response, seat=seat):
            raise ReplacementEffectError("The replacement no longer belongs to the ordered cast")
        event = batch.events[0]
        if frame.event_ids is not None:
            event_ids = frame.through_pending_escape_event(event)
            return set(journal).intersection(event_ids) if isinstance(journal, Mapping) else set()
        refs = frame.through_pending_payment(event)
        return _selected_zone_cost_journal_ids(journal, event, refs) if isinstance(journal, Mapping) else set()
    if not isinstance(journal,Mapping) or len(batch.events)!=1 or batch.events[0].kind!='zone.change':return set()
    event=batch.events[0];origin=event.payload.get('origin');destination=event.payload.get('destination')
    fields={field for start,end,field in FIXED_ZONE_CHANGE_COST_CONTRACTS.values() if start==origin and end==destination}
    refs=next((response[field] for field in sorted(fields) if response.get(field) is not None),None)
    if not isinstance(refs,(list,tuple)) or not 2<=len(refs)<=10 or any(type(ref) is not str or not ref for ref in refs) or len(set(refs))!=len(refs):return set()
    if not _casting_zone_cost_event_is_valid(event,response,seat=seat):return set()
    return _selected_zone_cost_journal_ids(journal, event, refs)


def _counted_activation_cost_event_is_valid(
    event: ReplaceableEvent, response: Mapping[str, Any], *, seat: str,
) -> bool:
    """Rebind the original cost destination after recorded replacements."""
    summary=response['cost_summary']
    if 'random_discard' in summary or 'mill_library' in summary:destination='graveyard'
    else:
        choices=summary['choose_cost']
        from ..rules.activation_zone_change_costs import ANNOUNCED_ZONE_COST_ORIGINS
        kind = choices[0].get('k')
        if kind in ANNOUNCED_ZONE_COST_ORIGINS:
            destination = 'graveyard'
        else:
            contract=FIXED_ZONE_CHANGE_COST_CONTRACTS.get(str(kind or ''))
            if contract is None:return False
            destination=contract[1]
    payload = {**dict(event.payload), 'destination': destination}
    original = ReplaceableEvent(
        event_id=event.event_id, kind=event.kind, affected_player=event.affected_player,
        affected_object=event.affected_object, payload=payload,
        applied_effects=event.applied_effects, children=event.children,
        entry_scope=event.entry_scope,
    )
    return _activation_zone_cost_event_is_valid(original, response, seat=seat)
