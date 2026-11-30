from __future__ import annotations

from typing import Mapping

from ...errors import GameRuleError
from ...milling import MillRequest, commit_mill, prepare_mill, resolve_mill_amounts
from ...semantic_runtime.mill_replacements import MILL_AMOUNT_EVENT, collect_mill_amount_replacements
from ..activation_zone_change_costs import counted_activation_replacement_selections


MILL_LIBRARY_ACTIVATION_COST_CAPABILITY = "activation.library_mill.fixed_cost"
MILL_LIBRARY_COST_REFS_FIELD = "_mill_library_cost_refs"


def _cost_request(host, actor, count):
    if type(count) is not int or count != 1:
        raise GameRuleError("The activation requires one card from your library")
    host._require_seat(actor, in_game=True)
    if len(host.state.players[actor].zones["library"]) < count:
        raise GameRuleError("The library does not contain enough cards for the Mill cost")
    return MillRequest(actor=actor, player=actor, count=count, reason="activated ability cost")


def mill_cost_continuation(response):
    summary = response.get("cost_summary")
    return (isinstance(summary, Mapping) and type(summary.get("mill_library")) is int
            and summary["mill_library"] == 1 and response.get("from") == "battlefield")


def mill_cost_amount_event_matches(event, response, seat):
    return (mill_cost_continuation(response) and event.kind == MILL_AMOUNT_EVENT
            and event.affected_player == seat and event.event_id == f"{MILL_AMOUNT_EVENT}:{seat}"
            and event.payload.get("actor") == seat and event.payload.get("player") == seat
            and type(event.payload.get("requested_count")) is int and event.payload["requested_count"] == 1
            and type(event.payload.get("count")) is int and event.payload["count"] > 0)


def pay_mill_library_activation_cost(host, actor, ability, response):
    request = _cost_request(host, actor, ability.mill_library_cost)
    journal = response.get("_mana_replacement_selections") or {}
    if not isinstance(journal, Mapping):
        raise GameRuleError("Mill cost replacement journal is malformed")
    selected = journal.get(f"{MILL_AMOUNT_EVENT}:{actor}", ())
    (amount,), unused = resolve_mill_amounts(host, (request,), selected)
    if unused:
        raise GameRuleError("Mill cost has unused amount replacement choices")
    plan = prepare_mill(host, request, effective_count=amount if amount != request.count else None)
    refs = tuple(identity.ref for identity in plan.top_first)
    sealed = response.get(MILL_LIBRARY_COST_REFS_FIELD)
    if sealed is not None and (not isinstance(sealed, (list, tuple)) or tuple(sealed) != refs):
        raise GameRuleError("The original top cards changed during the Mill cost")
    if response.get("cost_cards") or response.get("cost_objects"):
        raise GameRuleError("A fixed Mill cost does not select an object")
    selections = counted_activation_replacement_selections(response, refs)
    commit_mill(host, plan, replacement_selections=selections)


def freeze_mill_library_cost_response(host, actor, response, required):
    summary = response.get("cost_summary")
    if not isinstance(summary, Mapping) or "mill_library" not in summary:
        return response
    from ...abilities import choose_ability
    from .model import ActivationProposalRequest

    request = ActivationProposalRequest.from_submission(actor, response)
    source = host._resolve_object(actor, request.source_ref, zones=set(request.zones), controlled_only=True)
    ability = choose_ability(host._activated_abilities(source), request.ability_selector)
    if summary["mill_library"] != ability.mill_library_cost:
        raise GameRuleError("The activated Mill cost changed during the continuation")
    request = _cost_request(host, actor, ability.mill_library_cost)
    events = required.batch.events
    if all(event.kind == "zone.change" and event.payload.get("origin") == "library"
           and event.chooser == actor for event in events):
        refs = tuple(event.payload.get("object_ref") for event in events)
        if any(type(ref) is not str or not ref for ref in refs) or len(set(refs)) != len(refs):
            raise GameRuleError("Mill cost lost its original top cards")
        return {**response, MILL_LIBRARY_COST_REFS_FIELD: list(refs)}
    if any(event.kind == MILL_AMOUNT_EVENT for event in events) or collect_mill_amount_replacements(host, (actor,)):
        return response
    plan = prepare_mill(host, request)
    return {**response, MILL_LIBRARY_COST_REFS_FIELD: [identity.ref for identity in plan.top_first]}
