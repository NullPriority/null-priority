"""Return the committed public destination cards of an exact opponent sacrifice."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap


EVENT = "permanent.sacrificed"
CAPABILITY = "zone.return.committed_opponent_sacrifice"
MECHANIC = "committed-opponent-nontoken-sacrifice-return"
ARRIVALS = "sacrificed_public_arrivals"
VERSION = "sacrifice_return_version"
PUBLIC_DESTINATIONS = frozenset({"graveyard", "exile", "command"})
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_zone_change", "trigger.placement.apnap",
    "zone.composition.destination_result", "zone.change.destination_replacement",
    "attachment.aura.simple_object", "attachment.aura.typed_restriction",
)


@dataclass(frozen=True, slots=True)
class SacrificedCardArrival:
    object_id: str
    reference: str
    logical_object_id: str
    zone: str

    def __post_init__(self):
        if (any(type(value) is not str or not value for value in
                (self.object_id, self.reference, self.logical_object_id, self.zone))
                or self.zone not in PUBLIC_DESTINATIONS):
            raise ValueError("Sacrifice return requires an exact public card incarnation")

    def to_dict(self):
        return {
            "object_id": self.object_id, "reference": self.reference,
            "logical_object_id": self.logical_object_id, "zone": self.zone,
        }

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {"object_id", "reference", "logical_object_id", "zone"}:
            raise ValueError("Sacrifice return has a malformed physical arrival")
        return cls(**value)

    def matches(self, card):
        return (card is not None and card.ref == self.reference and card.zone == self.zone
                and card.logical_object_id == self.logical_object_id and card.is_card_object and not card.is_token)


def condition():
    return {"all": [
        {"field": "previous_controller", "op": "ne", "value": "$source.controller"},
        {"field": "token", "op": "eq", "value": False},
    ]}


def instruction():
    return {"op": "reanimate", VERSION: 1, ARRIVALS: "$context." + ARRIVALS, "source": "$stack"}


def uses_sacrifice_return(effect):
    return isinstance(effect, Mapping) and (VERSION in effect or ARRIVALS in effect)


def capture_sacrifice_arrivals(host, context, occurrence, parts):
    from ..event_card_return import committed_departure_arrivals
    from .event_subscriptions import event_has_capability_subscriber

    if occurrence.token or not event_has_capability_subscriber(host, EVENT, CAPABILITY):
        return context
    arrivals = committed_departure_arrivals(occurrence, parts, label="Sacrifice return")
    return {**context, ARRIVALS: [
        SacrificedCardArrival(
            part.object_id, part.card_ref, part.current_logical_object_id, part.destination,
        ).to_dict()
        for part in arrivals if part.card_object and not part.token and part.destination in PUBLIC_DESTINATIONS
    ]}


def decode_sacrifice_arrivals(value):
    if not isinstance(value, (list, tuple)):
        raise ValueError("Sacrifice return requires committed arrivals from its exact occurrence")
    arrivals = tuple(SacrificedCardArrival.from_dict(row) for row in value)
    if len({row.object_id for row in arrivals}) != len(arrivals):
        raise ValueError("Sacrifice return cannot repeat a physical card")
    return arrivals


def validate_resolved(effect):
    expected = set(instruction())
    if (not isinstance(effect, Mapping) or not expected <= set(effect) <=
            expected | {"_replacement_selections", "_runtime_source", "_aura_target_refs"}
            or effect["op"] != "reanimate" or type(effect[VERSION]) is not int or effect[VERSION] != 1
            or type(effect["source"]) is not str or not effect["source"] or effect["source"].startswith("$")
            or not isinstance(effect.get("_replacement_selections", ()), (list, tuple))):
        raise ValueError("Sacrifice return requires its closed resolving instruction")
    arrivals = decode_sacrifice_arrivals(effect[ARRIVALS])
    selections = effect.get("_aura_target_refs", {})
    if (not isinstance(selections, Mapping) or not set(selections) <= {row.object_id for row in arrivals}
            or any(type(ref) is not str or not ref for ref in selections.values())):
        raise ValueError("Sacrifice return Aura choices require their original public cards")
    return arrivals


def node_capabilities(effects, target_schema):
    if (target_schema is None and len(effects) == 1 and effects[0] == instruction()
            and type(effects[0].get(VERSION)) is int):
        return DEPENDENCIES
    return ()


def program_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if (CAPABILITY not in program.capability_dependencies
            and not any(uses_sacrifice_return(effect) for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = node_capabilities(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != (EVENT, "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition())
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or "one_or_more_event_batch" in program.coverage):
        raise ValueError("Sacrifice return requires its exact opponent nontoken occurrence")
    return required


def is_closed_sacrifice_return_program(program):
    try:
        required = program_dependencies(program)
    except (KeyError, TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def apply_sacrifice_return(host, effect, *, actor, reason):
    from ..entry_counters import capture_prospective_entry_characteristics
    from ..external_entry_state_model import PERMANENT_CARD_TYPES
    from ..zone_transitions import ZoneTransitionOwner

    try:
        arrivals = validate_resolved(effect)
        source = ResolutionEffectSource.from_effect(effect)
        item = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
        if (item is None or item.controller != actor or item.context.get("event") != EVENT
                or item.context.get("currently_resolving") is not True or effect["source"] != item.ref
                or item.context.get("token") is not False
                or decode_sacrifice_arrivals(item.context.get(ARRIVALS)) != arrivals):
            raise ValueError("Sacrifice return lost the resolving trigger and its original public arrivals")
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc

    cards = []
    for row in arrivals:
        card = host.state.cards.get(row.object_id)
        if not row.matches(card) or card.owner not in host.active_seats:
            continue
        _, type_line = capture_prospective_entry_characteristics(host, card=card, enter_face=None)
        if host._type_parts(type_line)[0] & PERMANENT_CARD_TYPES:
            cards.append(card)
    if not cards:
        return ()
    controllers = {card.object_id: actor for card in cards}
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        tuple((card.object_id, "battlefield") for card in cards), reason=reason, tapped=False,
        destination_controllers=controllers, putting_players=controllers,
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
        aura_target_refs=effect.get("_aura_target_refs"),
    )
    return tuple(card.ref for card in moved if card.zone == "battlefield")
