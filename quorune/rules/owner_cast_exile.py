"""Public targeted exile with an ordinary cast grant for the arriving card."""
from dataclasses import dataclass

from .airbend import AirbendCastPermission, TARGETED_FIELD, _current_exile_permission
from .event_subscriptions import FixedEventSubscription, fixed_event_subscription_condition
from ..replacement.immutable import FrozenMap

OWNER_VERSION = 6
SOUL_PARTITION_VERSION = 7
OWNER_CAPABILITY = "casting.lifecycle.owner_paid_exile_incarnation"
PERMISSION = "owner_paid_exile_permission"
SOUL_PARTITION_PERMISSION = "soul_partition_exile_permission"
BODY = ("Exile up to one target nonland permanent. "
        "For as long as that card remains exiled, its owner may cast it.")
SOUL_PARTITION_BODY = (
    "Exile target nonland permanent. "
    "For as long as that card remains exiled, its owner may play it. "
    "A spell cast by an opponent this way costs {2} more to cast."
)


@dataclass(frozen=True, slots=True)
class SoulPartitionPermission:
    owner: str
    logical_object_id: str
    caster: str

    def __post_init__(self):
        if any(type(v) is not str or not v for v in (self.owner, self.logical_object_id, self.caster)):
            raise ValueError("Soul Partition exile permission requires owner, incarnation, and caster")

    def to_dict(self):
        return {
            "schema_version": 1,
            "owner": self.owner,
            "logical_object_id": self.logical_object_id,
            "caster": self.caster,
        }

    @classmethod
    def from_dict(cls, value):
        if (
            not isinstance(value, dict)
            or set(value) != {"schema_version", "owner", "logical_object_id", "caster"}
            or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
        ):
            raise ValueError("Soul Partition exile permission has a closed identity record")
        return cls(value["owner"], value["logical_object_id"], value["caster"])


def soul_partition_effect():
    return {"op": "exile_all", TARGETED_FIELD: SOUL_PARTITION_VERSION, "cards": "$targets"}


def soul_partition_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_none": ["land"], "count": 1}


def soul_partition_result(body):
    if " ".join(body.split()).casefold() != SOUL_PARTITION_BODY.casefold():
        return None
    return ("soul-partition-owner-play-tax-v1", (soul_partition_effect(),), soul_partition_schema(), ("cr-115-targets",))


def soul_partition_payload_dependencies(effect):
    if type(effect[TARGETED_FIELD]) is not int or FrozenMap(effect) != FrozenMap(soul_partition_effect()):
        raise ValueError("Soul Partition requires its exact targeted nonland exile")
    return OWNER_CAPABILITY, "zone.move.fixed_public_set", "zone.change.destination_replacement"


def soul_partition_node_dependencies(effect, target):
    from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities

    if type(target.get("count")) is not int or FrozenMap(target) != FrozenMap(soul_partition_schema()):
        return ()
    return (
        *soul_partition_payload_dependencies(effect),
        "target.revalidate_resolution",
        *direct_target_predicate_capabilities(soul_partition_schema()),
    )


def grant_soul_partition_play(card, *, caster: str):
    if card.zone != "exile" or card.face_down or not card.is_card_object:
        raise ValueError("Expected a face-up exiled card")
    card.annotations[SOUL_PARTITION_PERMISSION] = SoulPartitionPermission(
        card.owner, card.logical_object_id, caster,
    ).to_dict()


def soul_partition_play_permission(card, seat):
    if card.zone != "exile" or card.owner != seat or card.face_down or not card.is_card_object:
        return None
    raw = card.annotations.get(SOUL_PARTITION_PERMISSION)
    if raw is None:
        return None
    try:
        permission = SoulPartitionPermission.from_dict(dict(raw))
    except (TypeError, ValueError):
        return None
    return permission if (permission.owner, permission.logical_object_id) == (seat, card.logical_object_id) else None


def soul_partition_opponent_tax(card, seat) -> int:
    permission = soul_partition_play_permission(card, seat)
    if permission is None or seat == permission.caster:
        return 0
    return 2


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
