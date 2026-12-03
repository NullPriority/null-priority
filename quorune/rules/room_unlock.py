from __future__ import annotations

"""One paid Room door unlock through the shared priority and payment owners."""

from dataclasses import dataclass, replace
from typing import Any, Mapping

from ..errors import GameRuleError
from ..mana_undo import clear_mana_undo_stack
from ..mana_restriction_model import ROOM_UNLOCK_MANA_SPEND_CONTEXT
from ..shared_type_doors import (
    DOOR_UNLOCKED_EVENT,
    FULLY_UNLOCKED_EVENT,
    ROOM_UNLOCK_EVENT_CAPABILITY,
    SHARED_TYPE_FORM,
    SHARED_TYPE_FORM_CAPABILITY,
    SharedTypeDoors,
    printed_shared_type_faces,
    shared_type_doors_enabled,
)
from ..trigger_processing import enqueue_trigger_batch
from ..util import mana_cost_to_vector
from .action_proposals import ActionOffer, freeze_json


ROOM_UNLOCK_ACTION = "unlock_room"
ROOM_UNLOCK_COST_EVENT = "room.unlock.cost.modify"
ROOM_UNLOCK_COST_HANDLER = "action.room.unlock-generic-reduction.v1"
ROOM_UNLOCK_COST_CAPABILITY = "action.room_unlock.fixed_generic_reduction"


def room_unlock_cost_descriptor(amount):
    if type(amount) is not int or not 1 <= amount <= 20:
        raise ValueError("Room unlock cost reductions require a fixed positive generic amount")
    return {"handler_id": ROOM_UNLOCK_COST_HANDLER, "schema_version": 1,
            "event": ROOM_UNLOCK_COST_EVENT, "amount": amount}


@dataclass(frozen=True, slots=True)
class RoomUnlockCostReductionHandler:
    handler_id: str = ROOM_UNLOCK_COST_HANDLER
    schema_version: int = 1
    event: str = ROOM_UNLOCK_COST_EVENT
    family: str = "action.room.unlock_cost"
    rule_references: tuple[str, ...] = ("116.2m", "118.7a", "709.5e")
    capability_dependencies: tuple[str, ...] = (ROOM_UNLOCK_COST_CAPABILITY,)

    def validate(self, descriptor):
        from ..semantic_runtime.context import SemanticNodeError

        try:
            expected = room_unlock_cost_descriptor(descriptor["amount"])
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if type(descriptor.get("schema_version")) is not int or dict(descriptor) != expected:
            raise SemanticNodeError("Room unlock cost reduction requires its exact static descriptor")
        return expected["amount"]

    def lower(self, descriptor, context):
        return (self.validate(descriptor),)


def _current_unlock_generic_reduction(host, seat):
    semantics = getattr(host, "semantics", None)
    if semantics is None or not semantics.programs_for_event(ROOM_UNLOCK_COST_EVENT):
        return 0
    from ..semantic_runtime.cast_costs import default_cast_cost_component_registry

    registry = default_cast_cost_component_registry()
    amount = 0
    for provider in host._semantic_event_sources(zones={"battlefield"}):
        if provider.zone != "battlefield" or provider.phased_out or provider.controller != seat:
            continue
        for key in host._effective_static_component_keys(provider):
            program = semantics.get(key)
            if (program is None or program.event != ROOM_UNLOCK_COST_EVENT
                    or not host.semantic_program_is_current_trusted(program)):
                continue
            for descriptor in program.handlers:
                reduction, = registry.lower(descriptor, None)
                amount += reduction
    return amount


def _display_reduced_unlock_cost(requirements):
    generic = requirements["GENERIC"]
    fixed = "".join("{" + symbol + "}" for symbol in ("W", "U", "B", "R", "G", "C")
                    for _ in range(requirements[symbol]))
    return (f"{{{generic}}}" if generic else "") + fixed or "{0}"


def build_room_unlock_offers(host: Any, seat: str, card: Any) -> tuple[ActionOffer, ...]:
    from ..card_program_faces import current_shared_type_doors
    doors = current_shared_type_doors(card)
    if (not shared_type_doors_enabled(host.state) or doors is None or card.zone != "battlefield"
            or card.controller != seat or host.state.priority_player != seat
            or card.face_down or card.phased_out):
        return ()
    try:
        host._sorcery_timing(seat)
    except GameRuleError:
        return ()
    overrides = card.annotations.get("copy_overrides")
    if overrides is not None:
        from .room_copy_values import room_copy_unlock_costs
        faces = room_copy_unlock_costs(overrides)
    else:
        faces = printed_shared_type_faces(host.card_record(card))
        if not faces:
            return ()
        doors = doors.rebind(tuple(face["name"] for face in faces))
    return tuple(offer for face in faces if face["name"] in doors.locked
                 if (offer := _build_paid_offer(host, seat, card, face)) is not None)


def _build_paid_offer(host: Any, seat: str, card: Any, face: Mapping[str, Any]) -> ActionOffer | None:
    cost = face.get("mana_cost")
    if not cost:
        return None
    requirements, complex_symbols = mana_cost_to_vector(cost)
    if complex_symbols:
        return None
    if requirements["GENERIC"]:
        reduction = _current_unlock_generic_reduction(host, seat)
        if reduction:
            requirements["GENERIC"] = max(0, requirements["GENERIC"] - reduction)
            cost = _display_reduced_unlock_cost(requirements)
    if not host._cost_is_affordable(
        seat, requirements, spend_context=ROOM_UNLOCK_MANA_SPEND_CONTEXT,
    ):
        return None
    name = face["name"]
    return ActionOffer(
        action_id=f"unlock-room:{card.ref}:{name}",
        action=ROOM_UNLOCK_ACTION,
        seat=seat,
        label=f"Unlock {name} for {cost}",
        expiry_revision=host.state.revision,
        payload=freeze_json({
            "kind": ROOM_UNLOCK_ACTION, "card": card.ref, "door": name,
            "room_incarnation": card.logical_object_id, "cost": cost,
            "requirements": requirements, "auto_pay": True,
        }),
    )


def commit_room_unlock(host: Any, *, seat: str, response: Mapping[str, Any]) -> None:
    host._check_priority(seat)
    ref, door = response.get("card"), response.get("door")
    if type(ref) is not str or not ref or type(door) is not str or not door:
        raise GameRuleError("A Room unlock requires a permanent and a door")
    card = host._resolve_object(seat, ref, zones={"battlefield"})
    offered = next((offer for offer in build_room_unlock_offers(host, seat, card)
                    if offer.to_dict()["door"] == door), None)
    if offered is None or response.get("room_incarnation") != card.logical_object_id:
        raise GameRuleError("The selected Room door cannot currently be unlocked")
    _validate_room_offer(host, offered, response)
    from ..card_program_faces import current_shared_type_doors
    prior = current_shared_type_doors(card)
    prepared = prior.unlock(door)
    clear_mana_undo_stack(host.state.players[seat].stats)
    mana_payment = host._pay_for_cost(
        seat, offered.to_dict()["requirements"], response, spend_context=ROOM_UNLOCK_MANA_SPEND_CONTEXT,
    )
    current = host.state.cards.get(card.object_id)
    if (current is None or current.zone != "battlefield" or current.controller != seat
            or current.logical_object_id != response["room_incarnation"]
            or current_shared_type_doors(current) != prior or current.face_down or current.phased_out):
        raise GameRuleError("The Room changed while its unlock cost was being paid")
    _set_room_doors(current, prepared)
    host._log(seat, "room.unlock_payment", f"{seat} paid to unlock {door}.", {
        "card": current.ref, "door": door, "payment": {key: value for key, value in mana_payment.spent.items() if value},
    }, changed_objects=[current.object_id], changed_players=[seat])
    batch = []
    collect_room_unlock_events(host, current, prior, prepared, actor=seat, trigger_batch=batch)
    enqueue_trigger_batch(host, batch)
    host.turn_priority.complete_special_action(seat)


def _set_room_doors(card, doors):
    card.shared_type_doors = doors


def current_effect_room_doors(host, card, actor):
    from ..card_program_faces import current_shared_type_doors

    if (card is None or card.zone != "battlefield" or card.controller != actor or card.face_down or card.phased_out
            or not shared_type_doors_enabled(host.state)):
        return None
    doors = current_shared_type_doors(card)
    if doors is None or not doors.locked:
        return None
    public = host._public_object_query_result(card)
    return doors if "room" in public.subtypes and "enchantment" in public.types else None


def commit_entry_room_unlock(host, intent):
    from .entry_reclaim_or_unlock import require_entry_reclaim_stack

    item = next((obj for obj in host.state.stack if obj.ref == intent.stack_ref), None)
    try:
        require_entry_reclaim_stack(host, item, intent.actor)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    selected = intent.selected
    card = host.state.cards.get(selected.identity.object_id)
    prior = current_effect_room_doors(host, card, intent.actor)
    if (prior is None or card.ref != selected.ref or card.logical_object_id != selected.identity.logical_object_id
            or selected.door not in prior.locked):
        return None
    after = prior.unlock(selected.door)
    _set_room_doors(card, after)
    batch = []
    collect_room_unlock_events(host, card, prior, after, actor=intent.actor, trigger_batch=batch)
    enqueue_trigger_batch(host, batch)
    return card.ref


def _validate_room_offer(host: Any, offer: ActionOffer, response: Mapping[str, Any]) -> None:
    supplied = response.get("proposal_fingerprint")
    if supplied is None:
        return
    expiry = response.get("expiry_revision")
    if (type(expiry) is not int or host.state.revision not in {expiry, expiry + 1}
            or supplied != replace(offer, expiry_revision=expiry).fingerprint):
        raise GameRuleError("The advertised Room unlock is stale")


def collect_room_unlock_events(
    host: Any, card: Any, before: SharedTypeDoors, after: SharedTypeDoors, *,
    actor: str, trigger_batch: list[Any],
) -> None:
    newly_unlocked = tuple(door for door in after.unlocked if door in before.locked)
    if not newly_unlocked:
        return
    context = {
        "card": card.ref, "card_object_id": card.object_id,
        "logical_object_id": card.logical_object_id, "controller": card.controller,
        "actor": actor,
    }
    for door in newly_unlocked:
        _publish_unlock(host, DOOR_UNLOCKED_EVENT, {**context, "door": door}, trigger_batch)
    if not after.locked:
        _publish_unlock(host, FULLY_UNLOCKED_EVENT, context, trigger_batch)


def _publish_unlock(host: Any, event: str, context: Mapping[str, Any], trigger_batch: list[Any]) -> None:
    actor = context["actor"]
    host._log(actor, event, f"{actor} unlocked {context.get('door') or context['card']}.",
              context, changed_objects=[context["card_object_id"]])
    host._dispatch_semantic_event(event, context, trigger_batch=trigger_batch)


def room_runtime_dependencies(program: Any) -> tuple[str, ...]:
    from .event_subscriptions import FixedEventSubscriptionSet

    condition = program.event_condition
    if (program.event == ROOM_UNLOCK_COST_EVENT
            or ROOM_UNLOCK_COST_CAPABILITY in getattr(program, "capability_dependencies", ())
            or any(handler.get("handler_id") == ROOM_UNLOCK_COST_HANDLER for handler in getattr(program, "handlers", ()))):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        if ((program.event, program.active_zone) != (ROOM_UNLOCK_COST_EVENT, "battlefield")
                or condition is not None or program.effects or program.target_schema is not None
                or program.cost_schema is not None or program.trigger_limit is not None or len(program.handlers) != 1
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
            raise ValueError("Room unlock reduction requires its complete current static program")
        RoomUnlockCostReductionHandler().validate(program.handlers[0])
        return (ROOM_UNLOCK_COST_CAPABILITY,)
    if isinstance(condition, Mapping) and "card_form_rule" in condition:
        descriptor = condition["card_form_rule"]
        if isinstance(descriptor, Mapping) and descriptor.get("kind") == SHARED_TYPE_FORM:
            _validate_shared_type_form(program, descriptor)
            return (SHARED_TYPE_FORM_CAPABILITY,)
    from .entry_reclaim_or_unlock import entry_reclaim_choice_runtime_dependencies

    if required := entry_reclaim_choice_runtime_dependencies(program):
        return required
    subscriptions = FixedEventSubscriptionSet.from_condition(condition)
    if program.event == DOOR_UNLOCKED_EVENT:
        face = program.provenance.get("face_id")
        expected = {"all": [
            {"field": "card", "op": "eq", "value": "$source.ref"},
            {"field": "actor", "op": "eq", "value": "$source.controller"},
            {"field": "door", "op": "eq", "value": face},
        ]}
        if type(face) is not str or not face or condition != expected or program.active_zone != "battlefield":
            raise ValueError("An own-door subscription requires its source, controller and printed face")
        return (ROOM_UNLOCK_EVENT_CAPABILITY,)
    if subscriptions is not None:
        full_unlock = subscriptions.subscription_for(FULLY_UNLOCKED_EVENT)
        if full_unlock is not None:
            return _validate_full_unlock_subscription(program, subscriptions, full_unlock)
    if program.event.removesuffix(".self") in {DOOR_UNLOCKED_EVENT, FULLY_UNLOCKED_EVENT}:
        raise ValueError("Room event requires its represented subscription")
    return ()


def _validate_full_unlock_subscription(program, subscriptions, full_unlock):
    seat = "$source.owner" if program.active_zone == "graveyard" else "$source.controller"
    actor = {"field": "actor", "op": "eq", "value": seat}
    if (program.event != "permanent.enter" or program.active_zone not in {"battlefield", "graveyard"}
            or len(subscriptions.subscriptions) != 2
            or subscriptions.subscription_for("permanent.enter") is None
            or full_unlock.to_dict()["condition"] != actor):
        raise ValueError("Full-unlock subscription requires independent entry and controller predicates")
    return (ROOM_UNLOCK_EVENT_CAPABILITY,)


def _validate_shared_type_form(program: Any, descriptor: Mapping[str, Any]) -> None:
    if (set(descriptor) != {"kind", "schema_version", "faces"}
            or type(descriptor["schema_version"]) is not int or descriptor["schema_version"] != 1
            or not isinstance(descriptor["faces"], (list, tuple))):
        raise ValueError("Shared type line form fields are malformed")
    doors = SharedTypeDoors(tuple(descriptor["faces"]))
    if (program.provenance.get("face_id") != doors.faces[0]
            or program.provenance.get("source_kind") != "type_line"
            or program.event != "intrinsic_ability" or program.active_zone != "all"
            or program.effects or program.handlers):
        raise ValueError("Shared type line form must be pinned to its first printed face")
