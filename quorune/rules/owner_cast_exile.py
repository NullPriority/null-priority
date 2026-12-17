"""Public targeted exile with an ordinary cast grant for the arriving card."""
from .airbend import AirbendCastPermission, TARGETED_FIELD, _current_exile_permission
from .event_subscriptions import FixedEventSubscription, fixed_event_subscription_condition
from ..replacement.immutable import FrozenMap

OWNER_VERSION = 6
OWNER_CAPABILITY = "casting.lifecycle.owner_paid_exile_incarnation"
PERMISSION = "owner_paid_exile_permission"
BODY = ("Exile up to one target nonland permanent. "
        "For as long as that card remains exiled, its owner may cast it.")


def owner_cast_result(body):
    if " ".join(body.split()).casefold() != BODY.casefold():
        return None
    return ("optional-nonland-owner-cast-v1", (owner_effect(),), schema(), ("cr-115-targets",))


def owner_effect():
    return {"op": "exile_all", TARGETED_FIELD: OWNER_VERSION, "cards": "$targets"}


def schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_none": ["land"], "up_to": 1}


def owner_payload_dependencies(effect):
    if type(effect[TARGETED_FIELD]) is not int or FrozenMap(effect) != FrozenMap(owner_effect()):
        raise ValueError("Owner-paid exile requires its exact announced target set")
    return OWNER_CAPABILITY, "zone.move.fixed_public_set", "zone.change.destination_replacement"


def owner_node_dependencies(effect, target):
    from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities

    if type(target.get("up_to")) is not int or FrozenMap(target) != FrozenMap(schema()):
        return ()
    singular = schema()
    singular["count"] = singular.pop("up_to")
    return (*owner_payload_dependencies(effect), "target.revalidate_resolution",
            *direct_target_predicate_capabilities(singular))


def owner_program_dependencies(program, required):
    source = {"field": "card", "op": "eq", "value": "$source.ref"}
    condition = fixed_event_subscription_condition((
        FixedEventSubscription("permanent.enter", source),
        FixedEventSubscription("damage.dealt", {"all": [
            source, {"field": "target_kind", "op": "eq", "value": "player"},
            {"field": "combat", "op": "truthy", "value": True},
        ]}),
    ))
    if (OWNER_CAPABILITY not in required or program.handlers or program.cost_schema is not None
            or (program.event, program.active_zone) != ("permanent.enter", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition)):
        raise ValueError("Owner-paid exile requires entry or combat damage to a player")
    return (*required, "trigger.subscription.fixed_multi_event", "trigger.event.normalized_damage")


def grant_owner_cast(card):
    if card.zone != "exile" or card.face_down or not card.is_card_object:
        raise ValueError("Expected a face-up exiled card")
    card.annotations[PERMISSION] = AirbendCastPermission(card.owner, card.logical_object_id).to_dict()


def owner_permission(card, seat):
    return _current_exile_permission(card, seat, PERMISSION) is not None
