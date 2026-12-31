"""Prepare life results belonging to selected zone replacements before committing a move."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256

from ..continuous_effect_model import ContinuousObjectIdentity
from ..life_change import LifeChangeError, LifeChangeRequest, prepare_life_change_batch
from ..replacement import ReplacementChoiceRequired, ReplacementEventBatch
from ..replacement.model import ReplacementSelection


from ..rules.linked_graveyard_play import ZONE_LIFE_FIELD
ZONE_LIFE_EVENT_PREFIX = "life.change.zone:"


def zone_life_event_ref(event_id):
    """Read the payment subject from a sealed zone-life event identity."""
    if type(event_id) is not str or not event_id.startswith(ZONE_LIFE_EVENT_PREFIX):
        return None
    fingerprint, separator, ref = event_id.removeprefix(ZONE_LIFE_EVENT_PREFIX).partition(":")
    if (not separator or not ref or len(fingerprint) != 24
            or any(character not in "0123456789abcdef" for character in fingerprint)):
        return None
    return ref


def zone_result_event_ref(event_id):
    """Recover the selected cost card without conflating followup event families."""
    from .graveyard_exile import direct_token_event_ref

    return zone_life_event_ref(event_id) or direct_token_event_ref(event_id)


def zone_result_cost_selections(journal, ref):
    from .graveyard_exile import direct_token_cost_selections

    return (*zone_life_cost_selections(journal, ref), *direct_token_cost_selections(journal, ref))


def _life_event_id(plan):
    source = plan.event.payload["object_ref"]
    identity = sha256(plan.logical_object_id.encode()).hexdigest()[:24]
    return f"{ZONE_LIFE_EVENT_PREFIX}{identity}:{source}"


def zone_life_cost_selections(journal, ref):
    """Keep full life-event IDs when resuming the selected object cost."""
    from ..replacement.model import ReplacementEffectError

    result = []
    for event_id, values in journal.items():
        if zone_life_event_ref(event_id) != ref:
            continue
        if not isinstance(values, (list, tuple)) or not values:
            raise ReplacementEffectError("The selected zone life's payment journal is malformed")
        for value in values:
            if isinstance(value, Mapping) and set(value) == {"effect_id", "event_id"} and value["event_id"] == event_id:
                value = value["effect_id"]
            if type(value) is not str or not value:
                raise ReplacementEffectError("The selected zone life's payment choice is malformed")
            result.append({"effect_id": value, "event_id": event_id})
    return tuple(result)


def split_zone_life_selections(selections):
    zone = []
    life = []
    for selection in selections:
        event_id = (selection.event_id if isinstance(selection, ReplacementSelection)
                    else selection.get("event_id") if isinstance(selection, Mapping) else None)
        parent = zone_life_event_ref(event_id)
        if parent is None:
            zone.append(selection)
        else:
            life.append((event_id, selection))
    return tuple(zone), tuple(life)


def zone_life_is_pending(batch):
    if len(batch.events) != 1:
        return False
    event, = batch.events
    payload = event.payload
    return (
        event.kind == "life.change" and zone_life_event_ref(event.event_id) is not None
        and payload.get("cause") == "selected_zone_replacement"
        and payload.get("source_controller") == event.affected_player
        and type(payload.get("requested_amount")) is int and payload["requested_amount"] > 0
        and type(payload.get("source")) is str and bool(payload["source"])
    )


def _life_request(plan, *, error_type):
    if plan.event is None or ZONE_LIFE_FIELD not in plan.event.payload:
        return None
    marker = plan.event.payload[ZONE_LIFE_FIELD]
    if not isinstance(marker, Mapping) or set(marker) != {"effect_id", "source", "controller", "amount"}:
        raise error_type("Selected zone life result has a closed descriptor")
    try:
        ContinuousObjectIdentity.from_dict(marker["source"])
    except (TypeError, ValueError) as exc:
        raise error_type("Selected zone life result lost its original source") from exc
    effect_id = marker["effect_id"]
    effect = next((value for value in plan.effects if value.effect_id == effect_id), None)
    if (
        type(marker["amount"]) is not int or marker["amount"] <= 0
        or type(marker["controller"]) is not str or not marker["controller"]
        or effect is None or effect_id not in plan.event.applied_effects
        or not any(operation.to_dict() == {"op": "set", "field": ZONE_LIFE_FIELD, "value": marker}
                   for operation in effect.operations)
        or type(plan.event.payload.get("object_ref")) is not str or not plan.event.payload["object_ref"]
    ):
        raise error_type("Selected zone life result lacks its applied replacement proof")
    controller = marker["controller"]
    return LifeChangeRequest(
        event_id=_life_event_id(plan), player=controller,
        amount=marker["amount"], source=effect.source_id, source_controller=controller,
        cause="selected_zone_replacement",
    )


def _all_zone_plans(plans):
    for plan in plans:
        yield plan
        yield from _all_zone_plans((*plan.devour_sacrifices, *plan.graveyard_copy_exiles,
            *((plan.entry_land_discard,) if plan.entry_land_discard is not None else ()),
            *((plan.entry_basic_land_sacrifice,) if plan.entry_basic_land_sacrifice is not None else ())))


def _bind_life_batches(plan, batches):
    children = tuple(_bind_life_batches(child, batches) for child in plan.devour_sacrifices)
    copied = tuple(_bind_life_batches(child, batches) for child in plan.graveyard_copy_exiles)
    discarded = (_bind_life_batches(plan.entry_land_discard, batches)
                 if plan.entry_land_discard is not None else None)
    sacrificed = (_bind_life_batches(plan.entry_basic_land_sacrifice, batches)
                  if plan.entry_basic_land_sacrifice is not None else None)
    life = (batches.get(_life_event_id(plan))
            if plan.event is not None and ZONE_LIFE_FIELD in plan.event.payload else None)
    if life is None and (children, copied, discarded, sacrificed) == (plan.devour_sacrifices,
            plan.graveyard_copy_exiles, plan.entry_land_discard, plan.entry_basic_land_sacrifice):
        return plan
    return replace(plan, replacement_life=life, devour_sacrifices=children,
                   graveyard_copy_exiles=copied, entry_land_discard=discarded,
                   entry_basic_land_sacrifice=sacrificed)


def prepare_zone_life_followups(host, prepared, selections=(), *, error_type):
    requests = tuple(request for plan in _all_zone_plans(prepared.values())
                     if (request := _life_request(plan, error_type=error_type)) is not None)
    if not requests:
        if selections:
            raise error_type("Zone life choices have no selected replacement")
        return prepared
    if host is None:
        raise error_type("Selected zone life results require a preflight host")
    seats = tuple(host.apnap_order())
    requests = tuple(sorted(requests, key=lambda request: seats.index(request.player)
                            if request.player in seats else len(seats)))
    from .life_prohibitions import collect_life_gain_permissions
    from .life_replacements import collect_life_change_replacement_effects

    effects = collect_life_change_replacement_effects(host)
    permissions = collect_life_gain_permissions(host)
    batches = {}
    consumed = set()
    for request in requests:
        if request.player not in seats:
            continue
        scoped = tuple(value for identity, value in selections if identity == request.event_id)
        if any(not isinstance(value, ReplacementSelection)
               and (not isinstance(value, Mapping) or set(value) != {"effect_id", "event_id"}
                    or type(value["effect_id"]) is not str or not value["effect_id"])
               for value in scoped):
            raise error_type("Selected zone life accepts only a scoped replacement identity")
        selected = tuple(value.effect_id if isinstance(value, ReplacementSelection) else value["effect_id"]
                         for value in scoped)
        if selected:
            consumed.add(request.event_id)
        try:
            result = prepare_life_change_batch(
                host, (request,), effects=effects, gain_permissions=permissions,
                selections=selected, batch_id="replacement:" + request.event_id,
            )
        except LifeChangeError as exc:
            raise error_type(str(exc)) from exc
        if result.pending is not None:
            raise ReplacementChoiceRequired(
                batch=ReplacementEventBatch(
                    batch_id=result.batch_id, events=result.events, apnap_order=seats, journal=result.journal,
                ),
                effects=result.effects, pending=result.pending,
            )
        batches[request.event_id] = result
    if {identity for identity, _value in selections} != consumed:
        raise error_type("Zone life choices do not match their selected replacements")
    return {object_id: _bind_life_batches(plan, batches) for object_id, plan in prepared.items()}


def validate_zone_life_batches(host, plans):
    from ..errors import GameRuleError
    from ..life_change import life_change_request_event, validate_life_change_batch

    for plan in plans:
        request = _life_request(plan, error_type=GameRuleError)
        expected = () if request is None or request.player not in host.active_seats else (
            life_change_request_event(request),
        )
        result = plan.replacement_life
        if (result.requested_events if result is not None else ()) != expected:
            raise GameRuleError("The move no longer matches its selected life-result preflight")
        if result is not None:
            try:
                validate_life_change_batch(host, result)
            except LifeChangeError as exc:
                raise GameRuleError(str(exc)) from exc


def commit_zone_life_batches(host, plans):
    from ..life_change import commit_life_change_batch, replan_life_change_batch

    output = []
    for plan in plans:
        if plan.replacement_life is None:
            continue
        committed = commit_life_change_batch(
            host, replan_life_change_batch(host, plan.replacement_life), dispatch_events=False,
        )
        output.extend(committed.records)
    return tuple(output)


def publish_zone_life_records(host, records):
    from ..player_result_events import dispatch_life_gain_records, dispatch_life_loss_records

    if records:
        dispatch_life_loss_records(host, records)
        dispatch_life_gain_records(host, records)
